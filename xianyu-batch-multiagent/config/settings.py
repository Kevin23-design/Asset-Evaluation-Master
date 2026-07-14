import json
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "xianyu-image-workflow" / "config.local.json"
)


def _present(value: Any) -> bool:
    return value is not None and value != ""


def load_workflow_config(config_path: Optional[str]) -> Tuple[Path, Dict[str, Any]]:
    resolved = Path(
        config_path
        or os.environ.get("XIANYU_IMAGE_CONFIG", "")
        or DEFAULT_CONFIG_PATH
    ).expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(
            f"Config file not found: {resolved}. "
            "Copy config.example.json to config.local.json."
        )

    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Config file is not valid JSON: {resolved}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"Config root must be an object: {resolved}")

    qwen = raw.get("qwen") or {}
    search = raw.get("search") or {}
    filters = search.get("filters") or {}
    browser = raw.get("browser") or {}
    validation = raw.get("validation") or {}
    options = {
        "apiKey": qwen.get("apiKey"),
        "model": qwen.get("model"),
        "baseUrl": qwen.get("baseUrl"),
        "timeoutMs": qwen.get("timeoutMs"),
        "queryCount": search.get("queryCount"),
        "perQuery": search.get("perQuery"),
        "limit": search.get("limit"),
        "continueOnError": search.get("continueOnError"),
        "minPrice": filters.get("minPrice"),
        "maxPrice": filters.get("maxPrice"),
        "province": filters.get("province"),
        "city": filters.get("city"),
        "browserDaemonUrl": browser.get("daemonUrl"),
        "browserCommandTimeoutMs": browser.get("commandTimeoutMs"),
        "browserSession": browser.get("session"),
        "browserIdleTimeout": browser.get("idleTimeout"),
        "browserContextId": browser.get("contextId"),
        "browserPreferredContextId": browser.get("preferredContextId"),
        "browserWindowMode": browser.get("windowMode"),
        "validationModel": validation.get("model"),
        "validationBatchSize": validation.get("batchSize"),
        "validationConcurrency": validation.get("concurrency"),
        "validationTimeoutMs": validation.get("timeoutMs"),
    }
    return resolved, {key: value for key, value in options.items() if _present(value)}
