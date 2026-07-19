import asyncio
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from agents.validation.validation_agent import _parse_json_object


PROMPT = """你是产品官网价格查询 Agent。请结合商品识别信息和用户补充信息，联网查找该特定产品在品牌或制造商官方网站公开的价格。
只接受品牌/制造商官网及其子域名，不得把电商平台、经销商、媒体、二手平台或维修服务页面作为价格证据。
优先核对品牌、完整型号、规格、销售地区和币种。无法确定具体型号时返回 ambiguous；官网没有公开价格时返回 not_found。
只输出 JSON 对象：
{"status":"found|not_found|ambiguous","product_name":"","brand":"","model":"","specification":"","official_domain":"","price":null,"currency":"CNY","price_type":"list|msrp|sale|unknown","source_url":"","source_title":"","evidence":"简短中文依据","query":"实际查询词"}
status=found 时 price 必须是数字，source_url 必须属于 official_domain。"""

BLOCKED_DOMAINS = {
    "goofish.com", "taobao.com", "tmall.com", "jd.com", "1688.com",
    "amazon.com", "smzdm.com", "suning.com", "pinduoduo.com",
}


class OfficialPriceAgent:
    def __init__(self, request_impl: Any = None):
        self.request_impl = request_impl or self._request_json

    async def search(
        self,
        recognition: Dict[str, Any],
        details: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        api_key = str(config.get("apiKey") or os.getenv("DASHSCOPE_API_KEY") or "").strip()
        if not api_key:
            raise ValueError("DASHSCOPE_API_KEY is not set")
        base_url = str(
            config.get("baseUrl")
            or os.getenv("DASHSCOPE_BASE_URL")
            or "https://dashscope.aliyuncs.com/compatible-mode/v1"
        ).rstrip("/")
        model = str(config.get("officialPriceModel") or config.get("model") or "qwen3.7-plus")
        timeout = float(config.get("officialPriceTimeoutMs") or 120_000) / 1000
        user_input = "\n".join(
            [
                PROMPT,
                "图片识别信息：" + json.dumps(recognition or {}, ensure_ascii=False),
                "用户补充信息：" + json.dumps(details or {}, ensure_ascii=False),
            ]
        )
        payload = {
            "model": model,
            "input": user_input,
            "tools": [{"type": "web_search"}, {"type": "web_extractor"}],
        }
        response = await asyncio.to_thread(
            self.request_impl,
            f"{base_url}/responses",
            payload,
            {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout,
        )
        content = self._output_text(response)
        result = _parse_json_object(content, "Official price API")
        return self._validate_result(result)

    @staticmethod
    def _output_text(response: Dict[str, Any]) -> str:
        if isinstance(response.get("output_text"), str):
            return response["output_text"]
        parts = []
        for output in response.get("output") or []:
            if not isinstance(output, dict):
                continue
            for content in output.get("content") or []:
                if isinstance(content, dict) and content.get("type") in {"output_text", "text"}:
                    parts.append(str(content.get("text") or ""))
        if not parts:
            raise ValueError("Official price API response is missing output text")
        return "\n".join(parts)

    @staticmethod
    def _validate_result(result: Dict[str, Any]) -> Dict[str, Any]:
        status = str(result.get("status") or "not_found").lower()
        if status not in {"found", "not_found", "ambiguous"}:
            status = "not_found"
        source_url = str(result.get("source_url") or "").strip()
        official_domain = str(result.get("official_domain") or "").lower().strip().lstrip(".")
        host = (urlparse(source_url).hostname or "").lower()
        blocked = any(host == domain or host.endswith(f".{domain}") for domain in BLOCKED_DOMAINS)
        official = bool(
            source_url.startswith(("http://", "https://"))
            and official_domain
            and (host == official_domain or host.endswith(f".{official_domain}"))
            and not blocked
        )
        try:
            price: Optional[float] = float(result.get("price")) if result.get("price") is not None else None
        except (TypeError, ValueError):
            price = None
        if status == "found" and (not official or price is None):
            status = "not_found"
            result["evidence"] = "未获得可验证的品牌官网价格证据。"
            price = None
        return {
            "status": status,
            "product_name": str(result.get("product_name") or ""),
            "brand": str(result.get("brand") or ""),
            "model": str(result.get("model") or ""),
            "specification": str(result.get("specification") or ""),
            "official_domain": official_domain,
            "price": price,
            "currency": str(result.get("currency") or "CNY"),
            "price_type": str(result.get("price_type") or "unknown"),
            "source_url": source_url if official else "",
            "source_title": str(result.get("source_title") or ""),
            "evidence": str(result.get("evidence") or ""),
            "query": str(result.get("query") or ""),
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
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Official price API failed (HTTP {exc.code}): {detail[:300]}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"Official price API request failed: {getattr(exc, 'reason', exc)}") from exc
