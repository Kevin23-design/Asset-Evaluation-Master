from datetime import datetime, timezone
from typing import Any, Dict, List

from agents.worker import ImageSearchWorker
from services.batch_scheduler import BatchScheduler, chunk_items


class AgentRouter:
    """Create worker agents and route image batches to the next idle worker."""

    def __init__(
        self,
        agents: int,
        agent_batch_size: int,
        search_options: Dict[str, Any],
        search_gateway: Any,
        validation_agent: Any,
        result_ranker: Any,
        progress_reporter: Any,
        top_k: int,
        candidate_limit: int,
        scheduler: BatchScheduler = None,
        worker_class: Any = ImageSearchWorker,
    ):
        self.agents = agents
        self.agent_batch_size = agent_batch_size
        self.search_options = search_options
        self.search_gateway = search_gateway
        self.validation_agent = validation_agent
        self.result_ranker = result_ranker
        self.progress_reporter = progress_reporter
        self.top_k = top_k
        self.candidate_limit = candidate_limit
        self.scheduler = scheduler or BatchScheduler()
        self.worker_class = worker_class

    async def route_images(self, images: List[str]) -> Dict[str, Any]:
        batches = chunk_items(images, self.agent_batch_size)
        batch_events: List[Dict[str, Any]] = []

        def create_worker(worker_number: int) -> Any:
            return self.worker_class(
                worker_id=f"agent-{worker_number}",
                search_options=self.search_options,
                search_gateway=self.search_gateway,
                validation_agent=self.validation_agent,
                result_ranker=self.result_ranker,
                progress_reporter=self.progress_reporter,
                top_k=self.top_k,
                candidate_limit=self.candidate_limit,
            )

        async def on_start(event: Dict[str, Any]) -> None:
            await self.progress_reporter.batch_started(
                worker_id=event["worker_id"],
                batch_index=event["batch_index"],
                batch_count=len(batches),
                image_count=len(event["batch"]),
            )
            batch_events.append(
                {
                    "worker_id": event["worker_id"],
                    "batch_index": event["batch_index"],
                    "image_count": len(event["batch"]),
                    "status": "started",
                    "started_at": datetime.now(timezone.utc).isoformat(),
                }
            )

        async def on_complete(event: Dict[str, Any]) -> None:
            batch_events.append(
                {
                    "worker_id": event["worker_id"],
                    "batch_index": event["batch_index"],
                    "image_count": len(event["batch"]),
                    "status": "completed",
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                }
            )

        items = await self.scheduler.run(
            batches=batches,
            concurrency=self.agents,
            create_worker=create_worker,
            on_batch_start=on_start,
            on_batch_complete=on_complete,
        )
        return {"items": items, "batches": batches, "batch_events": batch_events}
