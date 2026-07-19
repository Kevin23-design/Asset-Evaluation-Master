import tempfile
import unittest
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image

from web.excel_exporter import ExcelExporter
from web.official_price_agent import OfficialPriceAgent
from web.repository import Repository
from web.app import app
from web.task_runner import TaskRunner


class RepositoryTests(unittest.TestCase):
    def test_persists_task_event_and_valuation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "source.jpg"
            image_path.write_bytes(b"image")
            repository = Repository(root / "app.db")
            repository.create_task(
                "task-1",
                "测试任务",
                str(root / "config.json"),
                {"agents": 2},
                [{"id": "image-1", "original_name": "source.jpg", "stored_path": str(image_path)}],
            )
            event_id = repository.add_event("task-1", {"phase": "search", "message": "开始搜索"})
            self.assertTrue(repository.save_valuation("task-1", "image-1", 1200.5, "人工判断"))

            task = repository.get_task("task-1")
            self.assertEqual(task["images"][0]["valuation_price"], 1200.5)
            self.assertEqual(repository.list_events("task-1", event_id - 1)[0]["message"], "开始搜索")

    def test_migrates_existing_progress_event_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "legacy.db"
            connection = sqlite3.connect(database)
            connection.execute(
                """CREATE TABLE progress_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, timestamp TEXT,
                phase TEXT, level TEXT, worker_id TEXT, image TEXT, message TEXT,
                completed INTEGER, total INTEGER)"""
            )
            connection.commit()
            connection.close()

            repository = Repository(database)
            with repository._connection() as migrated:
                columns = {row["name"] for row in migrated.execute("PRAGMA table_info(progress_events)")}
            self.assertTrue({"agent_role", "agent_id", "agent_state"}.issubset(columns))


class OfficialPriceAgentTests(unittest.TestCase):
    def test_accepts_only_matching_official_domain(self):
        found = OfficialPriceAgent._validate_result(
            {
                "status": "found",
                "price": 3999,
                "official_domain": "maxhub.com",
                "source_url": "https://www.maxhub.com/product/a",
            }
        )
        blocked = OfficialPriceAgent._validate_result(
            {
                "status": "found",
                "price": 1999,
                "official_domain": "jd.com",
                "source_url": "https://item.jd.com/1.html",
            }
        )
        self.assertEqual(found["status"], "found")
        self.assertEqual(blocked["status"], "not_found")
        self.assertEqual(blocked["source_url"], "")


class ExcelExporterTests(unittest.TestCase):
    def test_generates_three_sheets_and_pending_valuation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            Image.new("RGB", (40, 30), "white").save(source)
            task = {
                "id": "task-1",
                "images": [
                    {
                        "original_name": "source.png",
                        "stored_path": str(source),
                        "status": "completed",
                        "valuation_price": None,
                        "valuation_note": "",
                        "result": {
                            "recognition": {"category": "显示器", "brand": "MAXHUB"},
                            "results": [{"rank": 1, "title": "候选", "price": "1000", "url": "https://example.test/item"}],
                        },
                        "official_price_runs": [],
                    }
                ],
            }
            output = ExcelExporter(root / "results").export(task)
            workbook = load_workbook(output)
            self.assertEqual(workbook.sheetnames, ["评估汇总", "二手候选", "官网证据"])
            self.assertEqual(workbook["评估汇总"]["I2"].value, "待评估")
            self.assertEqual(workbook["二手候选"]["D2"].value, "候选")


class WebApiTests(unittest.TestCase):
    def test_upload_task_and_save_valuation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "config.json"
            config.write_text("{}", encoding="utf-8")
            repository = Repository(root / "app.db")
            fake_runner = SimpleNamespace(start_search=Mock())
            with (
                patch("web.app.repository", repository),
                patch("web.app.runner", fake_runner),
                patch("web.app.UPLOADS_DIR", root / "uploads"),
                TestClient(app) as client,
            ):
                response = client.post(
                    "/api/tasks",
                    data={"name": "API 测试", "config_path": str(config), "agents": "2"},
                    files=[("files", ("source.jpg", b"not-a-real-image", "image/jpeg"))],
                )
                self.assertEqual(response.status_code, 202, response.text)
                task_id = response.json()["task_id"]
                task = client.get(f"/api/tasks/{task_id}").json()
                self.assertEqual(task["options"]["validationConcurrency"], 2)
                image_id = task["images"][0]["id"]
                saved = client.patch(
                    f"/api/tasks/{task_id}/images/{image_id}/valuation",
                    json={"price": 888.5, "note": "人工复核"},
                )
                self.assertEqual(saved.status_code, 200)
                self.assertEqual(repository.get_image(task_id, image_id)["valuation_price"], 888.5)
                fake_runner.start_search.assert_called_once_with(task_id)


class OfficialAgentEventTests(unittest.IsolatedAsyncioTestCase):
    async def test_official_search_emits_distinct_agent_identity_and_state(self):
        class FakeOfficialAgent:
            async def search(self, recognition, details, config):
                return {"status": "found", "price": 999, "source_url": "https://brand.example/product"}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "config.json"
            config.write_text("{}", encoding="utf-8")
            image_path = root / "source.jpg"
            image_path.write_bytes(b"image")
            repository = Repository(root / "app.db")
            repository.create_task(
                "task-1", "官网查询", str(config), {},
                [{"id": "image-1", "original_name": "source.jpg", "stored_path": str(image_path)}],
            )
            repository.save_image_result(
                "task-1", str(image_path),
                {"status": "completed", "recognition": {"brand": "Brand"}, "results": []},
            )
            repository.create_official_run("run-1", "task-1", "image-1", {"model": "A1"})
            runner = TaskRunner(repository, official_agent=FakeOfficialAgent())

            await runner._run_official_search("official:run-1", "run-1", "task-1", "image-1")

            events = repository.list_events("task-1")
            self.assertEqual([event["agent_state"] for event in events], ["running", "completed"])
            self.assertTrue(all(event["agent_role"] == "official_search" for event in events))
            self.assertTrue(all(event["agent_id"] == "official-run-1" for event in events))


if __name__ == "__main__":
    unittest.main()
