import asyncio
from pathlib import Path
from typing import Any, Dict

from agents import BatchSearchAgent
from config import load_workflow_config
from services import ProgressReporter

from .official_price_agent import OfficialPriceAgent
from .repository import Repository, utc_now


class TaskRunner:
    def __init__(self, repository: Repository, official_agent: OfficialPriceAgent = None):
        self.repository = repository
        self.official_agent = official_agent or OfficialPriceAgent()
        self.running: Dict[str, asyncio.Task] = {}

    def start_search(self, task_id: str) -> None:
        self.running[f"task:{task_id}"] = asyncio.create_task(self._run_search(task_id))

    async def _run_search(self, task_id: str) -> None:
        task = self.repository.get_task(task_id)
        if not task:
            return
        self.repository.set_task_status(task_id, "running")
        self.repository.add_event(task_id, {"phase": "system", "message": "任务开始执行"})

        async def event_sink(event: Dict[str, Any]) -> None:
            if event.get("phase") in {"completed", "failed"} and event.get("image"):
                await asyncio.to_thread(
                    self.repository.set_image_status,
                    task_id,
                    event["image"],
                    "completed" if event["phase"] == "completed" else "failed",
                )
            await asyncio.to_thread(self.repository.add_event, task_id, event)

        try:
            config_path, config_options = load_workflow_config(task["config_path"])
            options = {
                **config_options,
                **task["options"],
                "inputDir": str(Path(task["images"][0]["stored_path"]).parent),
            }
            agent = BatchSearchAgent(
                options,
                progress_reporter_factory=lambda total: ProgressReporter(
                    total=total, event_sink=event_sink
                ),
            )
            report = await agent.run(options)
            report["meta"]["config_path"] = str(config_path)
            for item in report.get("items") or []:
                self.repository.save_image_result(task_id, item["image"], item)
            self.repository.set_task_status(task_id, "completed", meta=report.get("meta") or {})
            self.repository.add_event(
                task_id,
                {
                    "phase": "system",
                    "message": "任务处理完成",
                    "completed": report["meta"].get("input_count"),
                    "total": report["meta"].get("input_count"),
                },
            )
        except Exception as exc:
            self.repository.set_task_status(task_id, "failed", error=str(exc))
            self.repository.add_event(
                task_id,
                {"phase": "system", "level": "error", "message": f"任务失败：{exc}"},
            )
        finally:
            self.running.pop(f"task:{task_id}", None)

    def start_official_search(self, run_id: str, task_id: str, image_id: str) -> None:
        key = f"official:{run_id}"
        self.running[key] = asyncio.create_task(
            self._run_official_search(key, run_id, task_id, image_id)
        )

    async def _run_official_search(
        self, key: str, run_id: str, task_id: str, image_id: str
    ) -> None:
        task = self.repository.get_task(task_id)
        image = self.repository.get_image(task_id, image_id)
        if not task or not image:
            return
        runs = image.get("official_price_runs") or []
        run = next((row for row in runs if row["id"] == run_id), None)
        if not run:
            return
        self.repository.start_official_run(run_id)
        self.repository.add_event(
            task_id,
            {
                "phase": "official_price",
                "image": image["stored_path"],
                "message": "正在查询品牌官网价格",
                "agent_role": "official_search",
                "agent_id": f"official-{run_id}",
                "agent_state": "running",
            },
        )
        try:
            _, config = load_workflow_config(task["config_path"])
            recognition = (image.get("result") or {}).get("recognition") or {}
            result = await self.official_agent.search(recognition, run["request"], config)
            self.repository.finish_official_run(run_id, result["status"], result)
            self.repository.add_event(
                task_id,
                {
                    "phase": "official_price",
                    "image": image["stored_path"],
                    "message": f"官网价格查询完成：{result['status']}",
                    "agent_role": "official_search",
                    "agent_id": f"official-{run_id}",
                    "agent_state": "completed",
                },
            )
        except Exception as exc:
            self.repository.finish_official_run(run_id, "failed", None, str(exc))
            self.repository.add_event(
                task_id,
                {
                    "phase": "official_price",
                    "level": "error",
                    "image": image["stored_path"],
                    "message": f"官网价格查询失败：{exc}",
                    "agent_role": "official_search",
                    "agent_id": f"official-{run_id}",
                    "agent_state": "failed",
                },
            )
        finally:
            self.running.pop(key, None)
