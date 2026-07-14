import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, TextIO


class ProgressReporter:
    """Print human-readable progress to stderr while preserving JSON stdout."""

    def __init__(self, total: int, stream: TextIO = None):
        self.total = total
        self.completed = 0
        self.stream = stream or sys.stderr
        self._lock = asyncio.Lock()

    async def batch_started(
        self, worker_id: str, batch_index: int, batch_count: int, image_count: int
    ) -> None:
        await self._write(
            f"[批次] {worker_id} 开始批次 {batch_index + 1}/{batch_count}，"
            f"共 {image_count} 张图片"
        )

    async def image_started(self, worker_id: str, image: str) -> None:
        await self._write(f"[搜索] {worker_id} 正在搜索 {Path(image).name}")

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
            self._print(
                f"[完成] {worker_id} {Path(image).name}：找到 {candidate_count} 个候选，"
                f"返回 {len(rows)} 个结果；整体进度 {self.completed}/{self.total}"
            )
            for row in rows:
                rank = row.get("rank", "-")
                title = str(row.get("title") or "(无标题)").strip()
                price = str(row.get("price") or "-").strip()
                url = str(row.get("url") or "-").strip()
                score = row.get("similarity_score")
                score_text = f"{float(score):.3f}" if score is not None else "未校验"
                decision = str(row.get("match_decision") or "-")
                self._print(
                    f"  #{rank} [{score_text}/{decision}] {title} | {price} | {url}"
                )

    async def validation_batch_started(
        self,
        worker_id: str,
        image: str,
        batch_index: int,
        batch_count: int,
        candidate_count: int,
    ) -> None:
        await self._write(
            f"[校验] {worker_id} {Path(image).name} 第 {batch_index}/{batch_count} 批，"
            f"共 {candidate_count} 个候选"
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
        await self._write(
            f"[校验完成] {worker_id} {Path(image).name} 第 {batch_index}/{batch_count} 批："
            f"成功 {validated_count}，失败 {failed_count}"
        )

    async def validation_batch_failed(
        self,
        worker_id: str,
        image: str,
        batch_index: int,
        batch_count: int,
        error: str,
    ) -> None:
        await self._write(
            f"[校验失败] {worker_id} {Path(image).name} 第 {batch_index}/{batch_count} 批：{error}"
        )

    async def validation_failed(self, worker_id: str, image: str, error: str) -> None:
        await self._write(
            f"[校验失败] {worker_id} {Path(image).name}：{error}，将保留原搜索候选"
        )

    async def image_failed(self, worker_id: str, image: str, error: str) -> None:
        async with self._lock:
            self.completed += 1
            self._print(
                f"[失败] {worker_id} {Path(image).name}：{error}；"
                f"整体进度 {self.completed}/{self.total}"
            )

    async def _write(self, message: str) -> None:
        async with self._lock:
            self._print(message)

    def _print(self, message: str) -> None:
        print(message, file=self.stream, flush=True)
