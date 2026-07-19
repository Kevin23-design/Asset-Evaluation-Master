import time
from typing import Any, Dict

from agents.router import AgentRouter
from agents.validation import ValidationAgentPool
from services.batch_scheduler import positive_int
from services.progress_reporter import ProgressReporter


class BatchSearchProcessor:
    """Coordinate scanning, routing, worker execution, and result aggregation."""

    def __init__(
        self,
        image_scanner: Any,
        search_gateway: Any,
        validation_agent: Any,
        result_ranker: Any,
        router_class: Any = AgentRouter,
        progress_reporter_factory: Any = None,
        validation_pool_class: Any = ValidationAgentPool,
    ):
        self.image_scanner = image_scanner
        self.search_gateway = search_gateway
        self.validation_agent = validation_agent
        self.result_ranker = result_ranker
        self.router_class = router_class
        self.progress_reporter_factory = progress_reporter_factory or ProgressReporter
        self.validation_pool_class = validation_pool_class

    async def process(self, options: Dict[str, Any]) -> Dict[str, Any]:
        started_at = time.monotonic()
        agents = positive_int(options.get("agents"), 2, 20, "agents")
        agent_batch_size = positive_int(
            options.get("agentBatchSize"), 5, 1000, "agentBatchSize"
        )
        top_k = positive_int(options.get("topK"), 3, 60, "topK")
        candidate_limit = positive_int(options.get("limit"), 30, 60, "limit")
        validation_batch_size = positive_int(
            options.get("validationBatchSize"), 5, 20, "validationBatchSize"
        )
        validation_concurrency = positive_int(
            options.get("validationConcurrency"), 2, 10, "validationConcurrency"
        )
        validation_timeout_ms = positive_int(
            options.get("validationTimeoutMs"), 120_000, 600_000, "validationTimeoutMs"
        )
        validation_model = str(
            options.get("validationModel")
            or options.get("model")
            or "qwen3.7-plus"
        ).strip()
        options = {
            **options,
            "validationBatchSize": validation_batch_size,
            "validationConcurrency": validation_concurrency,
            "validationTimeoutMs": validation_timeout_ms,
            "validationModel": validation_model,
        }
        images = self.image_scanner.scan_directory(options.get("inputDir"))
        progress_reporter = self.progress_reporter_factory(total=len(images))
        validation_pool = self.validation_pool_class(
            validation_agent=self.validation_agent,
            agents=validation_concurrency,
            default_options=options,
        )
        await validation_pool.start()

        router = self.router_class(
            agents=agents,
            agent_batch_size=agent_batch_size,
            search_options=options,
            search_gateway=self.search_gateway,
            validation_agent=validation_pool,
            result_ranker=self.result_ranker,
            progress_reporter=progress_reporter,
            top_k=top_k,
            candidate_limit=candidate_limit,
        )
        routed = None
        try:
            routed = await router.route_images(images)
        finally:
            await validation_pool.close(cancel=routed is None)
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
                "validationModel": validation_model,
                "validationBatchSize": validation_batch_size,
                "validationConcurrency": validation_concurrency,
                "validationTimeoutMs": validation_timeout_ms,
                "batch_count": len(routed["batches"]),
                "duration_ms": int((time.monotonic() - started_at) * 1000),
                "batch_events": routed["batch_events"],
            },
            "items": items,
        }
