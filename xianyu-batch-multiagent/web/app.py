import asyncio
import json
import re
import shutil
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import load_workflow_config
from services.image_scanner import SUPPORTED_EXTENSIONS

from .excel_exporter import ExcelExporter
from .repository import Repository
from .settings import (
    DATABASE_PATH,
    DEFAULT_CONFIG_PATH,
    FRONTEND_DIST,
    RESULTS_DIR,
    UPLOADS_DIR,
    ensure_runtime_dirs,
)
from .task_runner import TaskRunner


ensure_runtime_dirs()
repository = Repository(DATABASE_PATH)
runner = TaskRunner(repository)
exporter = ExcelExporter(RESULTS_DIR)

app = FastAPI(title="本地资产评估工作台", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ValuationRequest(BaseModel):
    price: Optional[float] = Field(default=None, ge=0)
    note: str = Field(default="", max_length=1000)


class OfficialPriceRequest(BaseModel):
    brand: str = Field(default="", max_length=100)
    model: str = Field(default="", max_length=160)
    specification: str = Field(default="", max_length=500)
    region: str = Field(default="中国大陆", max_length=100)
    details: str = Field(default="", max_length=2000)


def _task_or_404(task_id: str) -> Dict[str, Any]:
    task = repository.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    for image in task.get("images") or []:
        image["file_url"] = f"/api/tasks/{task_id}/images/{image['id']}/file"
    return task


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    bridge_ok = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:19825/status", timeout=1) as response:
            bridge_ok = response.status == 200
    except Exception:
        pass
    return {
        "ok": True,
        "config_exists": DEFAULT_CONFIG_PATH.is_file(),
        "browser_bridge": bridge_ok,
        "database": str(DATABASE_PATH),
    }


@app.post("/api/tasks", status_code=202)
async def create_task(
    files: List[UploadFile] = File(...),
    name: str = Form(default=""),
    config_path: str = Form(default=str(DEFAULT_CONFIG_PATH)),
    agents: int = Form(default=2, ge=1, le=20),
    agent_batch_size: int = Form(default=5, ge=1, le=1000),
    top_k: int = Form(default=3, ge=1, le=60),
    limit: int = Form(default=30, ge=1, le=60),
    query_count: int = Form(default=4, ge=1, le=8),
    per_query: int = Form(default=8, ge=1, le=20),
    validation_batch_size: int = Form(default=5, ge=1, le=20),
    validation_concurrency: int = Form(default=2, ge=1, le=10),
) -> Dict[str, Any]:
    if not files:
        raise HTTPException(status_code=400, detail="请至少上传一张图片")
    resolved_config, _ = load_workflow_config(config_path)
    task_id = uuid.uuid4().hex[:12]
    upload_dir = UPLOADS_DIR / task_id / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=False)
    saved = []
    try:
        for index, upload in enumerate(files):
            original_name = Path(upload.filename or f"image-{index + 1}.jpg").name
            extension = Path(original_name).suffix.lower()
            if extension not in SUPPORTED_EXTENSIONS:
                raise HTTPException(status_code=400, detail=f"不支持的图片格式：{original_name}")
            content = await upload.read(20 * 1024 * 1024 + 1)
            if len(content) > 20 * 1024 * 1024:
                raise HTTPException(status_code=400, detail=f"图片超过 20MB：{original_name}")
            safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(original_name).stem).strip("-.")
            stored = upload_dir / f"{index + 1:03d}-{safe_stem or 'image'}{extension}"
            stored.write_bytes(content)
            saved.append(
                {"id": uuid.uuid4().hex[:12], "original_name": original_name, "stored_path": str(stored.resolve())}
            )
        options = {
            "agents": agents,
            "agentBatchSize": agent_batch_size,
            "topK": top_k,
            "limit": limit,
            "queryCount": query_count,
            "perQuery": per_query,
            "validationBatchSize": validation_batch_size,
            "validationConcurrency": validation_concurrency,
        }
        repository.create_task(
            task_id,
            name.strip() or f"评估任务 {task_id}",
            str(resolved_config),
            options,
            saved,
        )
    except Exception:
        shutil.rmtree(upload_dir.parent, ignore_errors=True)
        raise
    runner.start_search(task_id)
    return {"task_id": task_id, "status": "queued"}


@app.get("/api/tasks")
async def list_tasks() -> Dict[str, Any]:
    return {"items": repository.list_tasks()}


@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str) -> Dict[str, Any]:
    return _task_or_404(task_id)


@app.post("/api/tasks/{task_id}/retry", status_code=202)
async def retry_task(task_id: str) -> Dict[str, Any]:
    task = _task_or_404(task_id)
    if task["status"] not in {"failed", "interrupted"}:
        raise HTTPException(status_code=409, detail="只有失败或中断的任务可以重试")
    repository.reset_task(task_id)
    runner.start_search(task_id)
    return {"task_id": task_id, "status": "queued"}


@app.get("/api/tasks/{task_id}/events")
async def task_events(
    task_id: str,
    after: int = 0,
    last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    _task_or_404(task_id)
    cursor = max(after, int(last_event_id or 0))

    async def stream():
        nonlocal cursor
        idle_ticks = 0
        while True:
            events = await asyncio.to_thread(repository.list_events, task_id, cursor)
            if events:
                idle_ticks = 0
                for event in events:
                    cursor = event["id"]
                    yield f"id: {cursor}\nevent: progress\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
            else:
                idle_ticks += 1
                if idle_ticks >= 10:
                    idle_ticks = 0
                    yield ": keep-alive\n\n"
            await asyncio.sleep(1.5)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/tasks/{task_id}/images/{image_id}/file")
async def image_file(task_id: str, image_id: str) -> FileResponse:
    image = repository.get_image(task_id, image_id)
    if not image or not Path(image["stored_path"]).is_file():
        raise HTTPException(status_code=404, detail="图片不存在")
    return FileResponse(image["stored_path"])


@app.patch("/api/tasks/{task_id}/images/{image_id}/valuation")
async def save_valuation(
    task_id: str, image_id: str, request: ValuationRequest
) -> Dict[str, Any]:
    if not repository.save_valuation(task_id, image_id, request.price, request.note.strip()):
        raise HTTPException(status_code=404, detail="图片不存在")
    return {"ok": True, "price": request.price, "note": request.note.strip()}


@app.post(
    "/api/tasks/{task_id}/images/{image_id}/official-price-searches",
    status_code=202,
)
async def create_official_search(
    task_id: str, image_id: str, request: OfficialPriceRequest
) -> Dict[str, Any]:
    if not repository.get_image(task_id, image_id):
        raise HTTPException(status_code=404, detail="图片不存在")
    run_id = uuid.uuid4().hex[:12]
    repository.create_official_run(run_id, task_id, image_id, request.model_dump())
    runner.start_official_search(run_id, task_id, image_id)
    return {"run_id": run_id, "status": "queued"}


@app.patch("/api/tasks/{task_id}/images/{image_id}/official-price-searches/{run_id}/select")
async def select_official_search(task_id: str, image_id: str, run_id: str) -> Dict[str, Any]:
    if not repository.select_official_run(task_id, image_id, run_id):
        raise HTTPException(status_code=404, detail="官网价格记录不存在")
    return {"ok": True}


@app.get("/api/tasks/{task_id}/export.xlsx")
async def export_task(task_id: str) -> FileResponse:
    task = _task_or_404(task_id)
    try:
        output = await asyncio.to_thread(exporter.export, task)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Excel 生成失败：{exc}") from exc
    return FileResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=output.name,
    )


if FRONTEND_DIST.is_dir():
    assets = FRONTEND_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def frontend_route(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="接口不存在")
        return FileResponse(FRONTEND_DIST / "index.html")
