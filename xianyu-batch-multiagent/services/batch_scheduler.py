import asyncio
from typing import Any, Awaitable, Callable, Dict, List, Sequence


def positive_int(value: Any, fallback: int, maximum: int, name: str) -> int:
    number = fallback if value is None or value == "" else int(value)
    if number <= 0 or number > maximum:
        raise ValueError(f"{name} must be an integer between 1 and {maximum}")
    return number


def chunk_items(items: Sequence[Any], chunk_size: int) -> List[List[Any]]:
    size = positive_int(chunk_size, 5, 1000, "agentBatchSize")
    return [list(items[index : index + size]) for index in range(0, len(items), size)]


class BatchScheduler:
    """Run a fixed worker pool; each worker pulls the next batch when idle."""

    async def run(
        self,
        batches: Sequence[Sequence[Any]],
        concurrency: int,
        create_worker: Callable[[int], Any],
        on_batch_start: Callable[[Dict[str, Any]], Awaitable[None]] = None,
        on_batch_complete: Callable[[Dict[str, Any]], Awaitable[None]] = None,
    ) -> List[Any]:
        maximum = positive_int(concurrency, 2, 20, "agents")
        if not batches:
            return []

        queue: asyncio.Queue = asyncio.Queue()
        for index, batch in enumerate(batches):
            queue.put_nowait((index, list(batch)))
        results: List[Any] = []
        result_lock = asyncio.Lock()

        async def run_worker(worker_number: int) -> None:
            worker = create_worker(worker_number)
            while True:
                try:
                    batch_index, batch = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                event = {
                    "worker_id": worker.id,
                    "batch_index": batch_index,
                    "batch": batch,
                }
                if on_batch_start:
                    await on_batch_start(event)
                batch_results = await worker.process_batch(batch)
                if on_batch_complete:
                    await on_batch_complete({**event, "batch_results": batch_results})
                async with result_lock:
                    results.extend(batch_results)
                queue.task_done()

        await asyncio.gather(
            *(run_worker(index + 1) for index in range(min(maximum, len(batches))))
        )
        return results
