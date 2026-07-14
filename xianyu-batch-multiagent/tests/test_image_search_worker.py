import unittest

from agents.worker.image_search_worker import ImageSearchWorker


class FakeGateway:
    async def search(self, image, options):
        return {
            "recognition": {"category": "显示器"},
            "results": [
                {"rank": 1, "title": "结果A", "url": "https://example.test/a"},
                {"rank": 2, "title": "结果B", "url": "https://example.test/b"},
                {"rank": 3, "title": "结果C", "url": "https://example.test/c"},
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


class ImageSearchWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_returns_search_top_k_directly(self):
        reporter = FakeReporter()
        worker = ImageSearchWorker(
            worker_id="agent-1",
            search_options={},
            search_gateway=FakeGateway(),
            progress_reporter=reporter,
            top_k=2,
            candidate_limit=30,
        )
        item = await worker.process_image("/tmp/source.jpg")

        self.assertEqual(item["status"], "completed")
        self.assertEqual([row["title"] for row in item["results"]], ["结果A", "结果B"])
        self.assertEqual(len(reporter.completed), 1)


if __name__ == "__main__":
    unittest.main()
