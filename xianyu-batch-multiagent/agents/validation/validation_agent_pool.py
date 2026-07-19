import asyncio
from typing import Any, Dict, Iterable, List, Optional

from .validation_agent import (
    ValidationAgent,
    _candidate_id,
    _positive_int,
    _source_image_url,
)


class ValidationAgentPool:
    """Route validation batches through a task-scoped fixed worker pool."""

    def __init__(
        self,
        validation_agent: ValidationAgent,
        agents: int = 2,
        default_options: Optional[Dict[str, Any]] = None,
    ):
        self.validation_agent = validation_agent
        self.agents = _positive_int(agents, 2, 10, "validationConcurrency")
        self.default_options = default_options or {}
        self._queue: asyncio.Queue = asyncio.Queue()
        self._workers: List[asyncio.Task] = []
        self._closed = False

    async def start(self) -> None:
        if self._closed:
            raise RuntimeError("ValidationAgentPool is closed")
        if self._workers:
            return
        self._workers = [
            asyncio.create_task(
                self._run_worker(f"validation-agent-{index}"),
                name=f"validation-agent-{index}",
            )
            for index in range(1, self.agents + 1)
        ]

    async def close(self, cancel: bool = False) -> None:
        if self._closed:
            return
        self._closed = True
        if not self._workers:
            return
        if cancel:
            for worker in self._workers:
                worker.cancel()
            while True:
                try:
                    job = self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                future = job.get("future") if isinstance(job, dict) else None
                if future and not future.done():
                    future.cancel()
                self._queue.task_done()
        else:
            await self._queue.join()
            for _ in self._workers:
                await self._queue.put(None)
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers = []

    async def validate_candidates(
        self,
        image: str,
        recognition: Dict[str, Any],
        candidates: Iterable[Dict[str, Any]],
        options: Optional[Dict[str, Any]] = None,
        progress_reporter: Any = None,
        worker_id: str = "agent",
    ) -> Dict[str, Any]:
        del worker_id  # The pool assigns validation work independently of search workers.
        await self.start()
        merged = {**self.default_options, **(options or {})}
        batch_size = _positive_int(
            merged.get("validationBatchSize"), 5, 20, "validationBatchSize"
        )
        prepared = []
        for index, candidate in enumerate(candidates, start=1):
            source_rank = candidate.get("source_candidate_rank") or candidate.get("rank") or index
            prepared.append(
                {
                    **candidate,
                    "candidate_id": _candidate_id(candidate, index),
                    "source_candidate_rank": source_rank,
                }
            )
        batches = [
            prepared[index : index + batch_size]
            for index in range(0, len(prepared), batch_size)
        ]
        if not batches:
            return self._report([], [], 0)

        source_image = await asyncio.to_thread(_source_image_url, image)
        loop = asyncio.get_running_loop()
        futures = []
        for batch_index, batch in enumerate(batches, start=1):
            future = loop.create_future()
            await self._queue.put(
                {
                    "future": future,
                    "image": image,
                    "source_image": source_image,
                    "recognition": recognition,
                    "candidates": batch,
                    "options": merged,
                    "progress_reporter": progress_reporter,
                    "batch_index": batch_index,
                    "batch_count": len(batches),
                }
            )
            futures.append(future)

        batch_results = await asyncio.gather(*futures)
        rows = [row for result in batch_results for row in result["rows"]]
        errors = [error for result in batch_results for error in result["errors"]]
        return self._report(rows, errors, len(batches))

    async def _run_worker(self, agent_id: str) -> None:
        while True:
            job = await self._queue.get()
            if job is None:
                self._queue.task_done()
                return
            try:
                result = await self._run_job(agent_id, job)
                future = job["future"]
                if not future.done():
                    future.set_result(result)
            except asyncio.CancelledError:
                future = job.get("future")
                if future and not future.done():
                    future.cancel()
                raise
            except Exception as exc:
                future = job.get("future")
                if future and not future.done():
                    future.set_exception(exc)
            finally:
                self._queue.task_done()

    async def _run_job(self, agent_id: str, job: Dict[str, Any]) -> Dict[str, Any]:
        reporter = job["progress_reporter"]
        batch = job["candidates"]
        if reporter:
            await reporter.validation_batch_started(
                agent_id,
                job["image"],
                job["batch_index"],
                job["batch_count"],
                len(batch),
            )
        try:
            rows = await self.validation_agent.validate_batch(
                source_image=job["source_image"],
                recognition=job["recognition"],
                candidates=batch,
                options=job["options"],
            )
            failed_rows = [
                row for row in rows if row["validation_status"] != "validated"
            ]
            errors = []
            if failed_rows:
                errors.append(
                    {
                        "batch_index": job["batch_index"],
                        "candidate_ids": [row["candidate_id"] for row in failed_rows],
                        "error": "模型结果缺少部分 candidate_id",
                    }
                )
            if reporter:
                await reporter.validation_batch_completed(
                    agent_id,
                    job["image"],
                    job["batch_index"],
                    job["batch_count"],
                    len(rows) - len(failed_rows),
                    len(failed_rows),
                )
            return {"rows": rows, "errors": errors}
        except Exception as exc:
            error = str(exc)
            rows = [self.validation_agent._unvalidated(candidate, error) for candidate in batch]
            if reporter:
                await reporter.validation_batch_failed(
                    agent_id,
                    job["image"],
                    job["batch_index"],
                    job["batch_count"],
                    error,
                )
            return {
                "rows": rows,
                "errors": [
                    {
                        "batch_index": job["batch_index"],
                        "candidate_ids": [row["candidate_id"] for row in batch],
                        "error": error,
                    }
                ],
            }

    @staticmethod
    def _report(
        rows: List[Dict[str, Any]], errors: List[Dict[str, Any]], batch_count: int
    ) -> Dict[str, Any]:
        validated_count = sum(
            row["validation_status"] == "validated" for row in rows
        )
        return {
            "candidates": rows,
            "summary": {
                "total_count": len(rows),
                "validated_count": validated_count,
                "failed_count": len(rows) - validated_count,
                "batch_count": batch_count,
                "errors": errors,
            },
        }
