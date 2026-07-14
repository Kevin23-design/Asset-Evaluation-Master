from typing import Any, Dict, Optional

from processors import BatchSearchProcessor
from services import ImageScanner, NodeSearchGateway


class BatchSearchAgent:
    """Top-level agent that initializes components and exposes one batch entry point."""

    def __init__(
        self,
        default_options: Optional[Dict[str, Any]] = None,
        image_scanner: Any = None,
        search_gateway: Any = None,
        processor_class: Any = BatchSearchProcessor,
    ):
        self.default_options = default_options or {}
        self.image_scanner = image_scanner or ImageScanner()
        self.search_gateway = search_gateway or NodeSearchGateway()
        self.processor = processor_class(
            image_scanner=self.image_scanner,
            search_gateway=self.search_gateway,
        )

    async def run(self, options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return await self.processor.process({**self.default_options, **(options or {})})
