#!/usr/bin/env python3
import json
import sys
import urllib.request
from pathlib import Path


def main() -> int:
    app_root = Path(__file__).resolve().parent
    config_path = app_root.parent / "xianyu-image-workflow" / "config.local.json"
    frontend = app_root / "frontend" / "dist" / "index.html"
    errors = []
    warnings = []
    if not config_path.is_file():
        errors.append(f"配置文件不存在：{config_path}")
    if not frontend.is_file():
        errors.append("前端尚未构建，请先执行：cd frontend && npm install && npm run build")
    try:
        with urllib.request.urlopen("http://127.0.0.1:19825/status", timeout=2) as response:
            if response.status != 200:
                warnings.append("OpenCLI Browser Bridge 状态异常，搜索任务暂时无法执行")
    except Exception:
        warnings.append("无法连接 OpenCLI Browser Bridge，仍将启动工作台供查看历史任务")
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if warnings:
        print(json.dumps({"ok": True, "warnings": warnings}, ensure_ascii=False, indent=2), file=sys.stderr)
    try:
        import uvicorn
    except ImportError:
        print("缺少 Python 依赖，请执行：python3 -m pip install -r requirements.txt", file=sys.stderr)
        return 1
    uvicorn.run("web.app:app", host="127.0.0.1", port=8000, reload=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
