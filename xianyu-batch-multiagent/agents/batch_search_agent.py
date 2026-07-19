from typing import Any, Dict, Optional

from agents.validation import ValidationAgent
from processors import BatchSearchProcessor
from services import ImageScanner, NodeSearchGateway, ResultRanker


class BatchSearchAgent:
    """Top-level agent that initializes components and exposes one batch entry point."""

    def __init__(
        self,
        default_options: Optional[Dict[str, Any]] = None,
        image_scanner: Any = None,
        search_gateway: Any = None,
        validation_agent: Any = None,
        result_ranker: Any = None,
        processor_class: Any = BatchSearchProcessor,
        progress_reporter_factory: Any = None,
    ):
        self.default_options = default_options or {}
        self.image_scanner = image_scanner or ImageScanner()
        self.search_gateway = search_gateway or NodeSearchGateway()
        self.validation_agent = validation_agent or ValidationAgent(self.default_options)
        self.result_ranker = result_ranker or ResultRanker()
        self.processor = processor_class(
            image_scanner=self.image_scanner,
            search_gateway=self.search_gateway,
            validation_agent=self.validation_agent,
            result_ranker=self.result_ranker,
            progress_reporter_factory=progress_reporter_factory,
        )

    async def run(self, options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return await self.processor.process({**self.default_options, **(options or {})})
