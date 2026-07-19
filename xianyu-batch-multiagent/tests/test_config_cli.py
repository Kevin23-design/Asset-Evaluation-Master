import json
import tempfile
import unittest
from pathlib import Path

from cli import build_parser, cli_options
from config.settings import load_workflow_config


class ConfigAndCliTests(unittest.TestCase):
    def test_validation_config_is_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "qwen": {"apiKey": "test"},
                        "validation": {
                            "model": "validation-model",
                            "batchSize": 5,
                            "concurrency": 2,
                            "timeoutMs": 90000,
                        },
                    }
                ),
                encoding="utf-8",
            )
            _, options = load_workflow_config(str(path))

        self.assertEqual(options["validationModel"], "validation-model")
        self.assertEqual(options["validationBatchSize"], 5)
        self.assertEqual(options["validationConcurrency"], 2)
        self.assertEqual(options["validationTimeoutMs"], 90000)

    def test_cli_validation_options_use_seconds_for_timeout(self):
        namespace = build_parser().parse_args(
            [
                "--input-dir",
                "./images",
                "--validation-model",
                "validation-model",
                "--validation-batch-size",
                "4",
                "--validation-concurrency",
                "2",
                "--validation-timeout",
                "150",
            ]
        )
        options = cli_options(namespace)

        self.assertEqual(options["validationModel"], "validation-model")
        self.assertEqual(options["validationBatchSize"], 4)
        self.assertEqual(options["validationConcurrency"], 2)
        self.assertEqual(options["validationTimeoutMs"], 150000)

    def test_validation_agents_is_an_alias_for_validation_concurrency(self):
        namespace = build_parser().parse_args(
            ["--input-dir", "./images", "--validation-agents", "3"]
        )

        self.assertEqual(cli_options(namespace)["validationConcurrency"], 3)


if __name__ == "__main__":
    unittest.main()
