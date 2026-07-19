#!/usr/bin/env python3
import argparse
import asyncio
import json
import sys
from typing import Any, Dict

from agents import BatchSearchAgent
from config import load_workflow_config
from services import CsvResultWriter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Multi-agent batch Xianyu image search")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--config")
    parser.add_argument("--agents", type=int, default=2)
    parser.add_argument("--agent-batch-size", type=int, default=5)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--query-count", type=int)
    parser.add_argument("--per-query", type=int)
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=float, help="Qwen timeout in seconds")
    parser.add_argument("--validation-model")
    parser.add_argument("--validation-batch-size", type=int, default=None)
    parser.add_argument(
        "--validation-concurrency",
        "--validation-agents",
        dest="validation_concurrency",
        type=int,
        default=None,
        help="Number of validation agents (default: 2)",
    )
    parser.add_argument(
        "--validation-timeout", type=float, help="Validation timeout in seconds"
    )
    parser.add_argument("--min-price")
    parser.add_argument("--max-price")
    parser.add_argument("--province")
    parser.add_argument("--city")
    return parser


def cli_options(namespace: argparse.Namespace) -> Dict[str, Any]:
    mapping = {
        "input_dir": "inputDir",
        "agents": "agents",
        "agent_batch_size": "agentBatchSize",
        "top_k": "topK",
        "limit": "limit",
        "query_count": "queryCount",
        "per_query": "perQuery",
        "model": "model",
        "validation_model": "validationModel",
        "validation_batch_size": "validationBatchSize",
        "validation_concurrency": "validationConcurrency",
        "min_price": "minPrice",
        "max_price": "maxPrice",
        "province": "province",
        "city": "city",
    }
    options = {
        target: getattr(namespace, source)
        for source, target in mapping.items()
        if getattr(namespace, source) is not None
    }
    if namespace.timeout is not None:
        options["timeoutMs"] = int(namespace.timeout * 1000)
    if namespace.validation_timeout is not None:
        options["validationTimeoutMs"] = int(namespace.validation_timeout * 1000)
    return options


async def main() -> int:
    args = build_parser().parse_args()
    try:
        config_path, config_options = load_workflow_config(args.config)
        options = {**config_options, **cli_options(args)}
        report = await BatchSearchAgent(options).run(options)
        report["meta"]["config_path"] = str(config_path)
        csv_result = CsvResultWriter().write(report)
        report["meta"]["csv_path"] = csv_result["path"]
        report["meta"]["csv_row_count"] = csv_result["row_count"]
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
