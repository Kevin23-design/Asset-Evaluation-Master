import time
from typing import Any, Dict

from agents.router import AgentRouter
from services.batch_scheduler import positive_int
from services.progress_reporter import ProgressReporter


class BatchSearchProcessor:
    """Coordinate scanning, routing, worker execution, and result aggregation."""

    def __init__(
        self,
        image_scanner: Any,
        search_gateway: Any,
        router_class: Any = AgentRouter,
    ):
        self.image_scanner = image_scanner
        self.search_gateway = search_gateway
        self.router_class = router_class

    async def process(self, options: Dict[str, Any]) -> Dict[str, Any]:
        started_at = time.monotonic()
        agents = positive_int(options.get("agents"), 2, 20, "agents")
        agent_batch_size = positive_int(
            options.get("agentBatchSize"), 5, 1000, "agentBatchSize"
        )
        top_k = positive_int(options.get("topK"), 3, 60, "topK")
        candidate_limit = positive_int(options.get("limit"), 30, 60, "limit")
        images = self.image_scanner.scan_directory(options.get("inputDir"))
        progress_reporter = ProgressReporter(total=len(images))

        router = self.router_class(
            agents=agents,
            agent_batch_size=agent_batch_size,
            search_options=options,
            search_gateway=self.search_gateway,
            progress_reporter=progress_reporter,
            top_k=top_k,
            candidate_limit=candidate_limit,
        )
        routed = await router.route_images(images)
        input_order = {image: index for index, image in enumerate(images)}
        items = sorted(routed["items"], key=lambda item: input_order[item["image"]])
        success_count = sum(item["status"] == "completed" for item in items)

        return {
            "meta": {
                "inputDir": str(options.get("inputDir")),
                "input_count": len(images),
                "success_count": success_count,
                "failed_count": len(items) - success_count,
                "agents": agents,
                "agentBatchSize": agent_batch_size,
                "topK": top_k,
                "candidateLimit": candidate_limit,
                "batch_count": len(routed["batches"]),
                "duration_ms": int((time.monotonic() - started_at) * 1000),
                "batch_events": routed["batch_events"],
            },
            "items": items,
        }
