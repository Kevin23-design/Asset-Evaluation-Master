import asyncio
import base64
import json
import mimetypes
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional


DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "qwen3.7-plus"
MAX_IMAGE_BYTES = 7 * 1024 * 1024

VALIDATION_PROMPT = """你是二手商品相似度校验 Agent。请将每个候选商品与目标图片中的商品进行比较。
综合使用目标图片、目标识别信息、候选图片和候选文本，重点判断品类、品牌、型号、主体结构、颜色、配件关系和商品完整性。
特别注意区分整机、配件、支架、订金、维修服务和引流商品。
只输出 JSON 对象，不要输出 Markdown。格式为：
{"results":[{"candidate_id":"候选ID","similarity_score":0到1,"match_decision":"match|uncertain|reject","match_reason":"简短中文理由"}]}
必须为输入中的每个 candidate_id 返回且只返回一条结果，不得修改 candidate_id。"""


def _positive_int(value: Any, fallback: int, maximum: int, name: str) -> int:
    number = fallback if value is None or value == "" else int(value)
    if number <= 0 or number > maximum:
        raise ValueError(f"{name} must be an integer between 1 and {maximum}")
    return number


def _parse_json_object(text: str, label: str) -> Dict[str, Any]:
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[-1].strip() == "```":
            lines = lines[1:-1]
        else:
            lines = lines[1:]
        cleaned = "\n".join(lines).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} returned invalid JSON: {cleaned[:300]}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} JSON root must be an object")
    return value


def _source_image_url(image: str) -> str:
    value = str(image or "").strip()
    if value.startswith(("http://", "https://", "data:image/")):
        return value
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Image file not found: {path}")
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError(f"Image exceeds 7 MB Base64 input limit: {path}")
    mime = mimetypes.guess_type(path.name)[0]
    if not mime or not mime.startswith("image/"):
        raise ValueError(f"Unsupported image format: {path.suffix or '(none)'}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _candidate_image(candidate: Dict[str, Any]) -> str:
    direct = str(candidate.get("image_url") or "").strip()
    if direct.startswith(("http://", "https://", "data:image/")):
        return direct
    for value in candidate.get("image_urls") or []:
        url = str(value or "").strip()
        if url.startswith(("http://", "https://", "data:image/")):
            return url
    return ""


def _candidate_id(candidate: Dict[str, Any], index: int) -> str:
    return str(candidate.get("candidate_id") or candidate.get("item_id") or f"candidate-{index}")


def _normalize_score(value: Any) -> float:
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _normalize_decision(value: Any, score: float) -> str:
    decision = str(value or "").strip().lower()
    if decision in {"match", "uncertain", "reject"}:
        return decision
    if score >= 0.72:
        return "match"
    if score >= 0.45:
        return "uncertain"
    return "reject"


def _candidate_text(candidate: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "candidate_id": candidate["candidate_id"],
        "title": candidate.get("title", ""),
        "price": candidate.get("price", ""),
        "brand": candidate.get("brand", ""),
        "condition": candidate.get("condition", ""),
        "location": candidate.get("location", ""),
        "badge": candidate.get("badge", ""),
        "want": candidate.get("want", ""),
        "matched_queries": candidate.get("matched_queries", []),
        "url": candidate.get("url", ""),
        "candidate_image_attached": bool(_candidate_image(candidate)),
    }


class ValidationAgent:
    """Validate candidate products in small multimodal batches."""

    def __init__(
        self,
        default_options: Optional[Dict[str, Any]] = None,
        request_impl: Optional[
            Callable[[str, Dict[str, Any], Dict[str, str], float], Dict[str, Any]]
        ] = None,
    ):
        self.default_options = default_options or {}
        self.request_impl = request_impl or self._request_json

    async def validate_candidates(
        self,
        image: str,
        recognition: Dict[str, Any],
        candidates: Iterable[Dict[str, Any]],
        options: Optional[Dict[str, Any]] = None,
        progress_reporter: Any = None,
        worker_id: str = "agent",
    ) -> Dict[str, Any]:
        merged = {**self.default_options, **(options or {})}
        batch_size = _positive_int(
            merged.get("validationBatchSize"), 5, 20, "validationBatchSize"
        )
        concurrency = _positive_int(
            merged.get("validationConcurrency"), 1, 10, "validationConcurrency"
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
            return {
                "candidates": [],
                "summary": {
                    "total_count": 0,
                    "validated_count": 0,
                    "failed_count": 0,
                    "batch_count": 0,
                    "errors": [],
                },
            }

        source_image = await asyncio.to_thread(_source_image_url, image)
        semaphore = asyncio.Semaphore(concurrency)

        async def run_batch(batch_index: int, batch: List[Dict[str, Any]]) -> Dict[str, Any]:
            async with semaphore:
                if progress_reporter:
                    await progress_reporter.validation_batch_started(
                        worker_id, image, batch_index + 1, len(batches), len(batch)
                    )
                try:
                    rows = await self.validate_batch(
                        source_image=source_image,
                        recognition=recognition,
                        candidates=batch,
                        options=merged,
                    )
                    failed = sum(row["validation_status"] != "validated" for row in rows)
                    partial_errors = []
                    if failed:
                        partial_errors.append(
                            {
                                "batch_index": batch_index + 1,
                                "candidate_ids": [
                                    row["candidate_id"]
                                    for row in rows
                                    if row["validation_status"] != "validated"
                                ],
                                "error": "模型结果缺少部分 candidate_id",
                            }
                        )
                    if progress_reporter:
                        await progress_reporter.validation_batch_completed(
                            worker_id,
                            image,
                            batch_index + 1,
                            len(batches),
                            len(rows) - failed,
                            failed,
                        )
                    return {"rows": rows, "errors": partial_errors}
                except Exception as exc:
                    error = str(exc)
                    rows = [self._unvalidated(candidate, error) for candidate in batch]
                    if progress_reporter:
                        await progress_reporter.validation_batch_failed(
                            worker_id, image, batch_index + 1, len(batches), error
                        )
                    return {
                        "rows": rows,
                        "errors": [
                            {
                                "batch_index": batch_index + 1,
                                "candidate_ids": [row["candidate_id"] for row in batch],
                                "error": error,
                            }
                        ],
                    }

        batch_results = await asyncio.gather(
            *(run_batch(index, batch) for index, batch in enumerate(batches))
        )
        rows = [row for result in batch_results for row in result["rows"]]
        errors = [error for result in batch_results for error in result["errors"]]
        validated_count = sum(row["validation_status"] == "validated" for row in rows)
        return {
            "candidates": rows,
            "summary": {
                "total_count": len(rows),
                "validated_count": validated_count,
                "failed_count": len(rows) - validated_count,
                "batch_count": len(batches),
                "errors": errors,
            },
        }

    async def validate_batch(
        self,
        source_image: str,
        recognition: Dict[str, Any],
        candidates: List[Dict[str, Any]],
        options: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        api_key = str(options.get("apiKey") or os.getenv("DASHSCOPE_API_KEY") or "").strip()
        if not api_key:
            raise ValueError("DASHSCOPE_API_KEY is not set")
        base_url = str(
            options.get("baseUrl") or os.getenv("DASHSCOPE_BASE_URL") or DEFAULT_BASE_URL
        ).rstrip("/")
        model = str(
            options.get("validationModel") or options.get("model") or DEFAULT_MODEL
        ).strip()
        timeout = float(options.get("validationTimeoutMs") or 120_000) / 1000

        content: List[Dict[str, Any]] = [
            {"type": "image_url", "image_url": {"url": source_image}},
            {
                "type": "text",
                "text": "\n\n".join(
                    [
                        VALIDATION_PROMPT,
                        "目标图片识别信息："
                        + json.dumps(recognition or {}, ensure_ascii=False, indent=2),
                        "候选商品信息："
                        + json.dumps(
                            [_candidate_text(candidate) for candidate in candidates],
                            ensure_ascii=False,
                            indent=2,
                        ),
                    ]
                ),
            },
        ]
        for candidate in candidates:
            image_url = _candidate_image(candidate)
            if image_url:
                content.extend(
                    [
                        {
                            "type": "text",
                            "text": f"下面是 candidate_id={candidate['candidate_id']} 的候选图片：",
                        },
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ]
                )

        payload = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        response = await asyncio.to_thread(
            self.request_impl,
            f"{base_url}/chat/completions",
            payload,
            {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout,
        )
        try:
            model_content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Validation API response is missing model content") from exc
        parsed = _parse_json_object(model_content, "Validation API")
        results = parsed.get("results")
        if not isinstance(results, list):
            raise ValueError("Validation API JSON must contain a results array")

        by_id = {}
        for result in results:
            if isinstance(result, dict):
                candidate_id = str(result.get("candidate_id") or "").strip()
                if candidate_id and candidate_id not in by_id:
                    by_id[candidate_id] = result

        rows = []
        for candidate in candidates:
            result = by_id.get(candidate["candidate_id"])
            if result is None:
                rows.append(self._unvalidated(candidate, "模型未返回该 candidate_id"))
                continue
            score = _normalize_score(result.get("similarity_score"))
            rows.append(
                {
                    **candidate,
                    "similarity_score": score,
                    "match_decision": _normalize_decision(
                        result.get("match_decision"), score
                    ),
                    "match_reason": str(
                        result.get("match_reason") or "模型未给出理由"
                    ).strip(),
                    "validation_status": "validated",
                    "validation_source": (
                        "image_and_text" if _candidate_image(candidate) else "text_only"
                    ),
                }
            )
        return rows

    @staticmethod
    def _unvalidated(candidate: Dict[str, Any], error: str) -> Dict[str, Any]:
        return {
            **candidate,
            "similarity_score": None,
            "match_decision": "unvalidated",
            "match_reason": f"校验失败：{error}",
            "validation_status": "unvalidated",
            "validation_source": (
                "image_and_text" if _candidate_image(candidate) else "text_only"
            ),
        }

    @staticmethod
    def _request_json(
        url: str, payload: Dict[str, Any], headers: Dict[str, str], timeout: float
    ) -> Dict[str, Any]:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Validation API request failed (HTTP {exc.code}): {detail[:300]}"
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RuntimeError(f"Validation API request failed: {reason}") from exc
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("Validation API returned invalid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("Validation API JSON root must be an object")
        return value
