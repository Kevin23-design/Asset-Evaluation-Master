import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from services.csv_result_writer import CSV_FIELDS, CsvResultWriter


class CsvResultWriterTests(unittest.TestCase):
    def test_flattens_products_and_keeps_failed_or_empty_images(self):
        report = {
            "items": [
                {
                    "image": "/images/one.jpg",
                    "status": "completed",
                    "worker_id": "agent-1",
                    "duration_ms": 1200,
                    "recognition": {
                        "category": "会议平板",
                        "brand": "MAXHUB",
                        "model": "V6",
                        "description": "带支架的大屏",
                    },
                    "results": [
                        {
                            "rank": 1,
                            "item_id": "item-1",
                            "title": "MAXHUB，会议平板\n九成新",
                            "price": "¥3000",
                            "condition": "九成新",
                            "brand": "MAXHUB",
                            "location": "上海",
                            "badge": "验货宝",
                            "want": "12",
                            "url": "https://example.test/item-1",
                            "image_url": "https://example.test/item-1.jpg",
                            "matched_queries": ["MAXHUB会议平板", "会议大屏"],
                            "similarity_score": 0.92,
                            "match_decision": "match",
                            "match_reason": "品牌、外观和支架一致",
                            "validation_status": "validated",
                            "validation_source": "image_and_text",
                        },
                        {
                            "rank": 2,
                            "item_id": "item-2",
                            "title": "会议显示器",
                            "image_urls": ["https://example.test/item-2.jpg"],
                            "similarity_score": 0.5,
                            "match_decision": "uncertain",
                            "validation_status": "validated",
                            "validation_source": "image_and_text",
                        },
                    ],
                },
                {
                    "image": "/images/two.jpg",
                    "status": "failed",
                    "worker_id": "agent-2",
                    "duration_ms": 500,
                    "error": "Browser timeout",
                    "recognition": None,
                    "results": [],
                },
                {
                    "image": "/images/three.jpg",
                    "status": "completed",
                    "worker_id": "agent-1",
                    "duration_ms": 300,
                    "recognition": {"category": "显示器"},
                    "results": [],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as directory:
            result = CsvResultWriter(directory).write(report)
            output_path = Path(result["path"])
            raw = output_path.read_bytes()
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))

        self.assertEqual(result["row_count"], 4)
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(rows[0]["title"], "MAXHUB，会议平板\n九成新")
        self.assertEqual(rows[0]["matched_queries"], "MAXHUB会议平板 | 会议大屏")
        self.assertEqual(rows[0]["similarity_score"], "0.92")
        self.assertEqual(rows[1]["image_url"], "https://example.test/item-2.jpg")
        self.assertEqual(rows[2]["image_status"], "failed")
        self.assertEqual(rows[2]["error"], "Browser timeout")
        self.assertEqual(rows[2]["item_id"], "")
        self.assertEqual(rows[3]["image_status"], "completed")
        self.assertEqual(rows[3]["source_category"], "显示器")

    def test_empty_report_writes_header_only(self):
        with tempfile.TemporaryDirectory() as directory:
            result = CsvResultWriter(directory).write({"items": []})
            output_path = Path(result["path"])
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.reader(handle))

        self.assertEqual(result["row_count"], 0)
        self.assertEqual(rows, [CSV_FIELDS])

    def test_same_timestamp_does_not_overwrite(self):
        generated_at = datetime.now().astimezone().replace(microsecond=0)
        with tempfile.TemporaryDirectory() as directory:
            writer = CsvResultWriter(directory)
            first = writer.write({"items": []}, generated_at=generated_at)
            second = writer.write({"items": []}, generated_at=generated_at)

        self.assertNotEqual(first["path"], second["path"])
        self.assertTrue(second["path"].endswith("-1.csv"))

    def test_write_failure_is_diagnosable(self):
        with tempfile.TemporaryDirectory() as directory:
            invalid_directory = Path(directory) / "not-a-directory"
            invalid_directory.write_text("file", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "Failed to write CSV results"):
                CsvResultWriter(str(invalid_directory)).write({"items": []})


if __name__ == "__main__":
    unittest.main()
