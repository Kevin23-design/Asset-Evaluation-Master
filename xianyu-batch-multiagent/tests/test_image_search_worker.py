import unittest

from agents.worker.image_search_worker import ImageSearchWorker
from services.result_ranker import ResultRanker


class FakeGateway:
    async def search(self, image, options):
        return {
            "recognition": {"category": "显示器"},
            "results": [
                {"rank": 1, "item_id": "a", "title": "结果A", "url": "https://example.test/a"},
                {"rank": 2, "item_id": "b", "title": "结果B", "url": "https://example.test/b"},
                {"rank": 3, "item_id": "c", "title": "结果C", "url": "https://example.test/c"},
            ],
            "meta": {"returned_results": 3},
        }


class FakeReporter:
    def __init__(self):
        self.completed = []

    async def image_started(self, worker_id, image):
        pass

    async def image_completed(self, worker_id, image, results, candidate_count):
        self.completed.append((worker_id, image, results, candidate_count))

    async def image_failed(self, worker_id, image, error):
        raise AssertionError(error)

    async def validation_failed(self, worker_id, image, error):
        raise AssertionError(error)


class FakeValidationAgent:
    async def validate_candidates(self, **kwargs):
        scores = {"a": 0.2, "b": 0.9, "c": None}
        rows = []
        for candidate in kwargs["candidates"]:
            score = scores[candidate["item_id"]]
            rows.append(
                {
                    **candidate,
                    "candidate_id": candidate["item_id"],
                    "source_candidate_rank": candidate["rank"],
                    "similarity_score": score,
                    "match_decision": "match" if score is not None else "unvalidated",
                    "match_reason": "test",
                    "validation_status": "validated" if score is not None else "unvalidated",
                    "validation_source": "text_only",
                }
            )
        return {
            "candidates": rows,
            "summary": {
                "total_count": 3,
                "validated_count": 2,
                "failed_count": 1,
                "batch_count": 1,
                "errors": [],
            },
        }


class FailingValidationAgent:
    async def validate_candidates(self, **kwargs):
        raise TimeoutError("validation timeout")


class ImageSearchWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_returns_validated_top_k(self):
        reporter = FakeReporter()
        worker = ImageSearchWorker(
            worker_id="agent-1",
            search_options={},
            search_gateway=FakeGateway(),
            validation_agent=FakeValidationAgent(),
            result_ranker=ResultRanker(),
            progress_reporter=reporter,
            top_k=2,
            candidate_limit=30,
        )
        item = await worker.process_image("/tmp/source.jpg")

        self.assertEqual(item["status"], "completed")
        self.assertEqual([row["title"] for row in item["results"]], ["结果B", "结果A"])
        self.assertEqual(item["recognition"], {"category": "显示器"})
        self.assertEqual(item["validation"]["failed_count"], 1)
        self.assertEqual(len(reporter.completed), 1)

    async def test_worker_keeps_search_results_when_validation_raises(self):
        reporter = FakeReporter()
        reporter.validation_failed = self._record_validation_failure
        self.validation_errors = []
        worker = ImageSearchWorker(
            worker_id="agent-1",
            search_options={},
            search_gateway=FakeGateway(),
            validation_agent=FailingValidationAgent(),
            result_ranker=ResultRanker(),
            progress_reporter=reporter,
            top_k=2,
            candidate_limit=30,
        )

        item = await worker.process_image("/tmp/source.jpg")

        self.assertEqual(item["status"], "completed")
        self.assertEqual(item["recognition"], {"category": "显示器"})
        self.assertEqual([row["title"] for row in item["results"]], ["结果A", "结果B"])
        self.assertTrue(all(row["validation_status"] == "unvalidated" for row in item["candidates"]))
        self.assertEqual(item["validation"]["failed_count"], 3)

    async def _record_validation_failure(self, worker_id, image, error):
        self.validation_errors.append(error)


if __name__ == "__main__":
    unittest.main()
