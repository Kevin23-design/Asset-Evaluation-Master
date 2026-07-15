import json
import tempfile
import unittest
from pathlib import Path

from agents.validation.validation_agent import ValidationAgent
from services.result_ranker import ResultRanker


def make_source_image(directory):
    path = Path(directory) / "source.png"
    path.write_bytes(bytes.fromhex("89504e470d0a1a0a"))
    return str(path)


class ValidationAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_batches_candidates_and_maps_reversed_ids(self):
        calls = []

        def fake_request(url, payload, headers, timeout):
            calls.append(payload)
            batch_number = len(calls) - 1
            ids = [
                [f"item-{index}" for index in range(1, 6)],
                [f"item-{index}" for index in range(6, 11)],
                ["item-11"],
            ][batch_number]
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "results": [
                                        {
                                            "candidate_id": candidate_id,
                                            "similarity_score": index / 10,
                                            "match_decision": "match",
                                            "match_reason": "匹配",
                                        }
                                        for index, candidate_id in enumerate(
                                            reversed(ids), start=1
                                        )
                                    ]
                                }
                            )
                        }
                    }
                ]
            }

        with tempfile.TemporaryDirectory() as directory:
            report = await ValidationAgent(
                {"apiKey": "test-key"}, request_impl=fake_request
            ).validate_candidates(
                image=make_source_image(directory),
                recognition={"category": "显示器"},
                candidates=[
                    {"item_id": f"item-{index}", "rank": index, "title": f"候选{index}"}
                    for index in range(1, 12)
                ],
            )

        self.assertEqual(len(calls), 3)
        self.assertEqual(report["summary"]["batch_count"], 3)
        self.assertEqual(report["summary"]["validated_count"], 11)
        self.assertEqual(
            [row["candidate_id"] for row in report["candidates"]],
            [f"item-{index}" for index in range(1, 12)],
        )

    async def test_request_contains_source_candidate_images_and_text(self):
        captured = {}

        def fake_request(url, payload, headers, timeout):
            captured.update(payload)
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "results": [
                                        {
                                            "candidate_id": "with-image",
                                            "similarity_score": 0.8,
                                            "match_decision": "match",
                                            "match_reason": "图片和标题一致",
                                        },
                                        {
                                            "candidate_id": "text-only",
                                            "similarity_score": 0.4,
                                            "match_decision": "uncertain",
                                            "match_reason": "缺少候选图片",
                                        },
                                    ]
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }

        with tempfile.TemporaryDirectory() as directory:
            report = await ValidationAgent(
                {"apiKey": "test-key"}, request_impl=fake_request
            ).validate_candidates(
                image=make_source_image(directory),
                recognition={"brand": "MAXHUB"},
                candidates=[
                    {
                        "item_id": "with-image",
                        "rank": 1,
                        "title": "MAXHUB会议平板",
                        "image_url": "https://example.test/a.jpg",
                    },
                    {"item_id": "text-only", "rank": 2, "title": "会议大屏"},
                ],
            )

        content = captured["messages"][0]["content"]
        image_blocks = [block for block in content if block["type"] == "image_url"]
        combined_text = "\n".join(
            block["text"] for block in content if block["type"] == "text"
        )
        self.assertEqual(len(image_blocks), 2)
        self.assertIn("MAXHUB", combined_text)
        self.assertIn("with-image", combined_text)
        self.assertEqual(report["candidates"][0]["validation_source"], "image_and_text")
        self.assertEqual(report["candidates"][1]["validation_source"], "text_only")

    async def test_invalid_batch_and_missing_id_only_fail_affected_candidates(self):
        call_count = 0

        def fake_request(url, payload, headers, timeout):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return {"choices": [{"message": {"content": "not json"}}]}
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "results": [
                                        {
                                            "candidate_id": "item-3",
                                            "similarity_score": 0.7,
                                            "match_decision": "match",
                                            "match_reason": "匹配",
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            }

        with tempfile.TemporaryDirectory() as directory:
            report = await ValidationAgent(
                {"apiKey": "test-key", "validationBatchSize": 2},
                request_impl=fake_request,
            ).validate_candidates(
                image=make_source_image(directory),
                recognition={},
                candidates=[
                    {"item_id": f"item-{index}", "rank": index, "title": str(index)}
                    for index in range(1, 5)
                ],
            )

        rows = report["candidates"]
        self.assertEqual(
            [row["validation_status"] for row in rows],
            ["unvalidated", "unvalidated", "validated", "unvalidated"],
        )
        self.assertEqual(report["summary"]["validated_count"], 1)
        self.assertEqual(report["summary"]["failed_count"], 3)
        self.assertEqual(len(report["summary"]["errors"]), 2)


class ResultRankerTests(unittest.TestCase):
    def test_returns_reject_and_unvalidated_to_fill_top_k(self):
        ranked = ResultRanker().rank(
            [
                {"title": "未校验", "rank": 1, "validation_status": "unvalidated", "similarity_score": None},
                {"title": "低分", "rank": 2, "validation_status": "validated", "similarity_score": 0.1, "match_decision": "reject"},
                {"title": "高分", "rank": 3, "validation_status": "validated", "similarity_score": 0.9, "match_decision": "match"},
            ],
            3,
        )
        self.assertEqual([row["title"] for row in ranked], ["高分", "低分", "未校验"])
        self.assertEqual([row["rank"] for row in ranked], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
