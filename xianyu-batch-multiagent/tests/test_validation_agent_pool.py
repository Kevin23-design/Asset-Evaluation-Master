import asyncio
import tempfile
import unittest
from pathlib import Path

from agents.validation import ValidationAgent, ValidationAgentPool


def make_source_image(directory: str, name: str = "source.png") -> str:
    path = Path(directory) / name
    path.write_bytes(bytes.fromhex("89504e470d0a1a0a"))
    return str(path)


class RecordingReporter:
    def __init__(self):
        self.started = []
        self.completed = []
        self.failed = []

    async def validation_batch_started(
        self, worker_id, image, batch_index, batch_count, candidate_count
    ):
        self.started.append((worker_id, Path(image).name, batch_index, candidate_count))

    async def validation_batch_completed(
        self, worker_id, image, batch_index, batch_count, validated_count, failed_count
    ):
        self.completed.append((worker_id, Path(image).name, batch_index))

    async def validation_batch_failed(
        self, worker_id, image, batch_index, batch_count, error
    ):
        self.failed.append((worker_id, Path(image).name, batch_index, error))


class FakeValidationAgent:
    _unvalidated = staticmethod(ValidationAgent._unvalidated)

    def __init__(self, fail_on_id=None):
        self.fail_on_id = fail_on_id
        self.active = 0
        self.max_active = 0
        self.calls = []
        self._lock = asyncio.Lock()

    async def validate_batch(self, source_image, recognition, candidates, options):
        ids = [candidate["candidate_id"] for candidate in candidates]
        async with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.calls.append(ids)
        await asyncio.sleep(0.02)
        async with self._lock:
            self.active -= 1
        if self.fail_on_id in ids:
            raise TimeoutError(f"timeout for {self.fail_on_id}")
        return [
            {
                **candidate,
                "similarity_score": 0.8,
                "match_decision": "match",
                "match_reason": "匹配",
                "validation_status": "validated",
                "validation_source": "text_only",
            }
            for candidate in candidates
        ]


class ValidationAgentPoolTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_agents_process_three_batches_and_preserve_order(self):
        validator = FakeValidationAgent()
        reporter = RecordingReporter()
        with tempfile.TemporaryDirectory() as directory:
            pool = ValidationAgentPool(validator, agents=2)
            await pool.start()
            report = await pool.validate_candidates(
                image=make_source_image(directory),
                recognition={"category": "显示器"},
                candidates=[
                    {"item_id": f"item-{index}", "rank": index}
                    for index in range(1, 12)
                ],
                options={"validationBatchSize": 5},
                progress_reporter=reporter,
            )
            await pool.close()

        self.assertEqual([len(batch) for batch in validator.calls], [5, 5, 1])
        self.assertEqual(validator.max_active, 2)
        self.assertEqual(
            {event[0] for event in reporter.started},
            {"validation-agent-1", "validation-agent-2"},
        )
        self.assertEqual(
            [row["candidate_id"] for row in report["candidates"]],
            [f"item-{index}" for index in range(1, 12)],
        )
        self.assertEqual(report["summary"]["batch_count"], 3)
        self.assertEqual(report["summary"]["validated_count"], 11)
        self.assertFalse(pool._workers)

    async def test_multiple_images_share_pool_and_respect_agent_limit(self):
        validator = FakeValidationAgent()
        reporter = RecordingReporter()
        with tempfile.TemporaryDirectory() as directory:
            pool = ValidationAgentPool(validator, agents=2)
            first = pool.validate_candidates(
                make_source_image(directory, "one.png"),
                {},
                [{"item_id": f"one-{index}"} for index in range(4)],
                {"validationBatchSize": 2},
                reporter,
                "search-agent-1",
            )
            second = pool.validate_candidates(
                make_source_image(directory, "two.png"),
                {},
                [{"item_id": f"two-{index}"} for index in range(4)],
                {"validationBatchSize": 2},
                reporter,
                "search-agent-2",
            )
            reports = await asyncio.gather(first, second)
            await pool.close()

        self.assertEqual(validator.max_active, 2)
        self.assertEqual(len(validator.calls), 4)
        self.assertEqual([report["summary"]["validated_count"] for report in reports], [4, 4])
        self.assertEqual({event[1] for event in reporter.started}, {"one.png", "two.png"})

    async def test_failed_batch_only_marks_its_candidates_unvalidated(self):
        validator = FakeValidationAgent(fail_on_id="item-3")
        reporter = RecordingReporter()
        with tempfile.TemporaryDirectory() as directory:
            pool = ValidationAgentPool(validator, agents=2)
            report = await pool.validate_candidates(
                make_source_image(directory),
                {},
                [{"item_id": f"item-{index}"} for index in range(1, 5)],
                {"validationBatchSize": 2},
                reporter,
            )
            await pool.close()

        self.assertEqual(
            [row["validation_status"] for row in report["candidates"]],
            ["validated", "validated", "unvalidated", "unvalidated"],
        )
        self.assertEqual(report["summary"]["validated_count"], 2)
        self.assertEqual(report["summary"]["failed_count"], 2)
        self.assertEqual(len(report["summary"]["errors"]), 1)
        self.assertEqual(len(reporter.failed), 1)

    async def test_empty_candidates_do_not_submit_jobs(self):
        validator = FakeValidationAgent()
        with tempfile.TemporaryDirectory() as directory:
            pool = ValidationAgentPool(validator, agents=2)
            report = await pool.validate_candidates(
                make_source_image(directory), {}, [], {"validationBatchSize": 5}
            )
            await pool.close()

        self.assertEqual(validator.calls, [])
        self.assertEqual(report["summary"]["batch_count"], 0)

    async def test_cancelled_pool_stops_workers_and_pending_submission(self):
        validator = FakeValidationAgent()
        with tempfile.TemporaryDirectory() as directory:
            pool = ValidationAgentPool(validator, agents=2)
            pending = asyncio.create_task(
                pool.validate_candidates(
                    make_source_image(directory),
                    {},
                    [{"item_id": f"item-{index}"} for index in range(20)],
                    {"validationBatchSize": 1},
                )
            )
            while not validator.calls:
                await asyncio.sleep(0)
            await pool.close(cancel=True)
            with self.assertRaises(asyncio.CancelledError):
                await pending

        self.assertFalse(pool._workers)


if __name__ == "__main__":
    unittest.main()
