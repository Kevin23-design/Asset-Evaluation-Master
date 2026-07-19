import asyncio
import inspect
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Optional, TextIO


class ProgressReporter:
    """Print human-readable progress to stderr while preserving JSON stdout."""

    def __init__(
        self,
        total: int,
        stream: TextIO = None,
        event_sink: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ):
        self.total = total
        self.completed = 0
        self.stream = stream or sys.stderr
        self.event_sink = event_sink
        self._lock = asyncio.Lock()

    async def batch_started(
        self, worker_id: str, batch_index: int, batch_count: int, image_count: int
    ) -> None:
        await self._write(
            f"[批次] {worker_id} 开始批次 {batch_index + 1}/{batch_count}，"
            f"共 {image_count} 张图片",
            phase="batch",
            worker_id=worker_id,
            agent_role="search",
            agent_id=f"search-{worker_id}",
            agent_state="running",
        )

    async def image_started(self, worker_id: str, image: str) -> None:
        await self._write(
            f"[搜索] {worker_id} 正在搜索 {Path(image).name}",
            phase="search",
            worker_id=worker_id,
            image=image,
            agent_role="search",
            agent_id=f"search-{worker_id}",
            agent_state="running",
        )

    async def image_completed(
        self,
        worker_id: str,
        image: str,
        results: Iterable[Dict[str, Any]],
        candidate_count: int,
    ) -> None:
        rows = list(results)
        async with self._lock:
            self.completed += 1
            message = (
                f"[完成] {worker_id} {Path(image).name}：找到 {candidate_count} 个候选，"
                f"返回 {len(rows)} 个结果；整体进度 {self.completed}/{self.total}"
            )
            self._print(message)
            await self._emit(
                message,
                phase="completed",
                worker_id=worker_id,
                image=image,
                completed=self.completed,
                total=self.total,
                agent_role="search",
                agent_id=f"search-{worker_id}",
                agent_state="completed",
            )
            for row in rows:
                rank = row.get("rank", "-")
                title = str(row.get("title") or "(无标题)").strip()
                price = str(row.get("price") or "-").strip()
                url = str(row.get("url") or "-").strip()
                score = row.get("similarity_score")
                score_text = f"{float(score):.3f}" if score is not None else "未校验"
                decision = str(row.get("match_decision") or "-")
                row_message = f"  #{rank} [{score_text}/{decision}] {title} | {price} | {url}"
                self._print(row_message)
                await self._emit(
                    row_message,
                    phase="result",
                    worker_id=worker_id,
                    image=image,
                    agent_role="search",
                    agent_id=f"search-{worker_id}",
                    agent_state="completed",
                )

    async def validation_batch_started(
        self,
        worker_id: str,
        image: str,
        batch_index: int,
        batch_count: int,
        candidate_count: int,
    ) -> None:
        agent_id = self._validation_agent_id(worker_id)
        await self._write(
            f"[校验] {agent_id} {Path(image).name} 第 {batch_index}/{batch_count} 批，"
            f"共 {candidate_count} 个候选",
            phase="validation",
            worker_id=agent_id,
            image=image,
            agent_role="validation",
            agent_id=agent_id,
            agent_state="running",
        )

    async def validation_batch_completed(
        self,
        worker_id: str,
        image: str,
        batch_index: int,
        batch_count: int,
        validated_count: int,
        failed_count: int,
    ) -> None:
        agent_id = self._validation_agent_id(worker_id)
        await self._write(
            f"[校验完成] {agent_id} {Path(image).name} 第 {batch_index}/{batch_count} 批："
            f"成功 {validated_count}，失败 {failed_count}",
            phase="validation",
            worker_id=agent_id,
            image=image,
            agent_role="validation",
            agent_id=agent_id,
            agent_state="completed",
        )

    async def validation_batch_failed(
        self,
        worker_id: str,
        image: str,
        batch_index: int,
        batch_count: int,
        error: str,
    ) -> None:
        agent_id = self._validation_agent_id(worker_id)
        await self._write(
            f"[校验失败] {agent_id} {Path(image).name} 第 {batch_index}/{batch_count} 批：{error}",
            phase="validation",
            level="error",
            worker_id=agent_id,
            image=image,
            agent_role="validation",
            agent_id=agent_id,
            agent_state="failed",
        )

    async def validation_failed(self, worker_id: str, image: str, error: str) -> None:
        agent_id = self._validation_agent_id(worker_id)
        await self._write(
            f"[校验失败] {agent_id} {Path(image).name}：{error}，将保留原搜索候选",
            phase="validation",
            level="error",
            worker_id=agent_id,
            image=image,
            agent_role="validation",
            agent_id=agent_id,
            agent_state="failed",
        )

    async def image_failed(self, worker_id: str, image: str, error: str) -> None:
        async with self._lock:
            self.completed += 1
            message = (
                f"[失败] {worker_id} {Path(image).name}：{error}；"
                f"整体进度 {self.completed}/{self.total}"
            )
            self._print(message)
            await self._emit(
                message,
                phase="failed",
                level="error",
                worker_id=worker_id,
                image=image,
                completed=self.completed,
                total=self.total,
                agent_role="search",
                agent_id=f"search-{worker_id}",
                agent_state="failed",
            )

    async def raw_progress(
        self, message: str, worker_id: str = "", image: str = ""
    ) -> None:
        await self._write(
            message,
            phase="search",
            worker_id=worker_id,
            image=image,
            agent_role="search",
            agent_id=f"search-{worker_id}",
            agent_state="running",
        )

    async def _write(self, message: str, **event: Any) -> None:
        async with self._lock:
            self._print(message)
            await self._emit(message, **event)

    async def _emit(self, message: str, **event: Any) -> None:
        if not self.event_sink:
            return
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "phase": event.pop("phase", "system"),
            "level": event.pop("level", "info"),
            "message": message,
            **event,
        }
        result = self.event_sink(payload)
        if inspect.isawaitable(result):
            await result

    def _print(self, message: str) -> None:
        print(message, file=self.stream, flush=True)

    @staticmethod
    def _validation_agent_id(worker_id: str) -> str:
        value = str(worker_id or "agent-1")
        return value if value.startswith("validation-") else f"validation-{value}"
