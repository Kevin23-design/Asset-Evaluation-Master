import time
from pathlib import Path
from typing import Any, Dict, Iterable, List


def _normalize_candidate(candidate: Dict[str, Any]) -> Dict[str, Any]:
    image_urls = [url for url in (candidate.get("image_urls") or []) if url]
    image_url = str(candidate.get("image_url") or (image_urls[0] if image_urls else "")).strip()
    return {
        **candidate,
        "image_url": image_url,
        "image_urls": image_urls or ([image_url] if image_url else []),
    }


class ImageSearchWorker:
    """A worker agent processes images in its assigned batch sequentially."""

    def __init__(
        self,
        worker_id: str,
        search_options: Dict[str, Any],
        search_gateway: Any,
        progress_reporter: Any,
        top_k: int,
        candidate_limit: int,
    ):
        self.id = worker_id
        self.search_options = search_options
        self.search_gateway = search_gateway
        self.progress_reporter = progress_reporter
        self.top_k = top_k
        self.candidate_limit = candidate_limit

    async def process_batch(self, images: Iterable[str]) -> List[Dict[str, Any]]:
        results = []
        for image in images:
            results.append(await self.process_image(image))
        return results

    async def process_image(self, image: str) -> Dict[str, Any]:
        started_at = time.monotonic()
        await self.progress_reporter.image_started(self.id, image)
        try:
            report = await self.search_gateway.search(
                image,
                {
                    **self.search_options,
                    "limit": self.candidate_limit,
                    "progressWorkerId": self.id,
                    "progressImageName": Path(image).name,
                },
            )
            candidates = [
                _normalize_candidate(candidate)
                for candidate in (report.get("results") or [])[: self.candidate_limit]
            ]
            results = [dict(candidate) for candidate in candidates[: self.top_k]]
            for index, result in enumerate(results, start=1):
                result["rank"] = index
            item = {
                "image": image,
                "status": "completed",
                "worker_id": self.id,
                "duration_ms": int((time.monotonic() - started_at) * 1000),
                "recognition": report.get("recognition"),
                "candidates": candidates,
                "results": results,
                "meta": report.get("meta"),
            }
            await self.progress_reporter.image_completed(
                self.id, image, results, len(candidates)
            )
            return item
        except Exception as exc:
            await self.progress_reporter.image_failed(self.id, image, str(exc))
            return {
                "image": image,
                "status": "failed",
                "worker_id": self.id,
                "duration_ms": int((time.monotonic() - started_at) * 1000),
                "recognition": None,
                "candidates": [],
                "results": [],
                "error": str(exc),
            }
