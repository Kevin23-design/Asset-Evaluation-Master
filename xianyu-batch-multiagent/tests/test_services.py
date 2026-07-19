import asyncio
import io
import tempfile
import unittest
from pathlib import Path

from services.batch_scheduler import BatchScheduler, chunk_items
from services.image_scanner import ImageScanner
from services.progress_reporter import ProgressReporter


class ServiceTests(unittest.TestCase):
    def test_scanner_returns_supported_files_in_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "b.jpg").write_bytes(b"")
            (root / "a.png").write_bytes(b"")
            (root / "notes.txt").write_text("", encoding="utf-8")
            (root / "nested").mkdir()
            (root / "nested" / "c.jpg").write_bytes(b"")

            images = ImageScanner().scan_directory(directory)

        self.assertEqual([Path(path).name for path in images], ["a.png", "b.jpg"])

    def test_chunk_items_uses_agent_batch_size(self):
        self.assertEqual(chunk_items([1, 2, 3, 4, 5, 6], 5), [[1, 2, 3, 4, 5], [6]])

class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def test_scheduler_respects_worker_concurrency(self):
        active = 0
        max_active = 0
        lock = asyncio.Lock()

        class Worker:
            def __init__(self, worker_id):
                self.id = worker_id

            async def process_batch(self, batch):
                nonlocal active, max_active
                async with lock:
                    active += 1
                    max_active = max(max_active, active)
                await asyncio.sleep(0.01)
                async with lock:
                    active -= 1
                return batch

        await BatchScheduler().run(
            batches=[[1], [2], [3], [4]],
            concurrency=2,
            create_worker=lambda worker_id: Worker(worker_id),
        )
        self.assertEqual(max_active, 2)

    async def test_progress_reporter_prints_results_and_progress(self):
        stream = io.StringIO()
        reporter = ProgressReporter(total=2, stream=stream)
        await reporter.image_started("agent-1", "/tmp/1.jpg")
        await reporter.image_completed(
            "agent-1",
            "/tmp/1.jpg",
            [{"rank": 1, "title": "商品A", "price": "¥100", "url": "https://example.test/1"}],
            candidate_count=5,
        )
        output = stream.getvalue()
        self.assertIn("正在搜索 1.jpg", output)
        self.assertIn("整体进度 1/2", output)
        self.assertIn("商品A", output)

    async def test_progress_reporter_separates_search_and_validation_agents(self):
        events = []
        reporter = ProgressReporter(total=1, stream=io.StringIO(), event_sink=events.append)
        await reporter.image_started("agent-1", "/tmp/1.jpg")
        await reporter.validation_batch_started("agent-1", "/tmp/1.jpg", 1, 1, 3)
        await reporter.validation_batch_completed("agent-1", "/tmp/1.jpg", 1, 1, 3, 0)

        self.assertEqual(events[0]["agent_id"], "search-agent-1")
        self.assertEqual(events[0]["agent_role"], "search")
        self.assertEqual(events[1]["agent_id"], "validation-agent-1")
        self.assertEqual(events[1]["agent_state"], "running")
        self.assertEqual(events[2]["agent_state"], "completed")


if __name__ == "__main__":
    unittest.main()
