import csv
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


CSV_FIELDS = [
    "generated_at",
    "source_image",
    "image_status",
    "worker_id",
    "duration_ms",
    "error",
    "source_category",
    "source_brand",
    "source_model",
    "source_description",
    "result_rank",
    "item_id",
    "title",
    "price",
    "condition",
    "brand",
    "location",
    "badge",
    "want",
    "url",
    "image_url",
    "matched_queries",
    "similarity_score",
    "match_decision",
    "match_reason",
    "validation_status",
    "validation_source",
]


def _flatten_list(value: Any) -> str:
    if not isinstance(value, (list, tuple)):
        return str(value or "")
    return " | ".join(str(item).strip() for item in value if str(item).strip())


def _first_image_url(result: Dict[str, Any]) -> str:
    direct = str(result.get("image_url") or "").strip()
    if direct:
        return direct
    return str(next((url for url in result.get("image_urls") or [] if url), "")).strip()


class CsvResultWriter:
    """Flatten a batch report into an Excel-friendly CSV file."""

    def __init__(self, default_results_dir: Optional[str] = None):
        project_root = Path(__file__).resolve().parents[2]
        self.default_results_dir = Path(
            default_results_dir or project_root / "results"
        ).expanduser().resolve()

    def write(
        self,
        report: Dict[str, Any],
        results_dir: Optional[str] = None,
        generated_at: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        output_dir = Path(results_dir).expanduser().resolve() if results_dir else self.default_results_dir
        timestamp = (generated_at or datetime.now().astimezone()).astimezone()
        rows = list(self._rows(report, timestamp.isoformat()))

        temporary_path = None
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8-sig",
                newline="",
                prefix=".batch-results-",
                suffix=".tmp",
                dir=output_dir,
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                writer = csv.DictWriter(temporary, fieldnames=CSV_FIELDS)
                writer.writeheader()
                writer.writerows(rows)
                temporary.flush()
                os.fsync(temporary.fileno())

            output_path = self._publish_without_overwrite(
                temporary_path,
                output_dir,
                timestamp.strftime("%Y%m%d-%H%M%S"),
            )
            temporary_path = None
            return {"path": str(output_path), "row_count": len(rows)}
        except Exception as exc:
            raise RuntimeError(f"Failed to write CSV results: {exc}") from exc
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _publish_without_overwrite(
        temporary_path: Path, output_dir: Path, timestamp: str
    ) -> Path:
        suffix = 0
        while True:
            name_suffix = "" if suffix == 0 else f"-{suffix}"
            output_path = output_dir / f"batch-results-{timestamp}{name_suffix}.csv"
            try:
                os.link(temporary_path, output_path)
                temporary_path.unlink()
                return output_path
            except FileExistsError:
                suffix += 1

    @staticmethod
    def _rows(report: Dict[str, Any], generated_at: str) -> Iterable[Dict[str, Any]]:
        for item in report.get("items") or []:
            recognition = item.get("recognition") or {}
            results: List[Optional[Dict[str, Any]]] = list(item.get("results") or [])
            if not results:
                results = [None]
            for result in results:
                product = result or {}
                yield {
                    "generated_at": generated_at,
                    "source_image": item.get("image", ""),
                    "image_status": item.get("status", ""),
                    "worker_id": item.get("worker_id", ""),
                    "duration_ms": item.get("duration_ms", ""),
                    "error": item.get("error", ""),
                    "source_category": recognition.get("category", ""),
                    "source_brand": recognition.get("brand", ""),
                    "source_model": recognition.get("model", ""),
                    "source_description": recognition.get("description", ""),
                    "result_rank": product.get("rank", ""),
                    "item_id": product.get("item_id", ""),
                    "title": product.get("title", ""),
                    "price": product.get("price", ""),
                    "condition": product.get("condition", ""),
                    "brand": product.get("brand", ""),
                    "location": product.get("location", ""),
                    "badge": product.get("badge", ""),
                    "want": product.get("want", ""),
                    "url": product.get("url", ""),
                    "image_url": _first_image_url(product),
                    "matched_queries": _flatten_list(product.get("matched_queries")),
                    "similarity_score": product.get("similarity_score", ""),
                    "match_decision": product.get("match_decision", ""),
                    "match_reason": product.get("match_reason", ""),
                    "validation_status": product.get("validation_status", ""),
                    "validation_source": product.get("validation_source", ""),
                }
