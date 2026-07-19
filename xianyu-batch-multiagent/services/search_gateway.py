import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional


class NodeSearchGateway:
    """Bridge Python agents to the existing Node search public API."""

    def __init__(self, node_binary: str = "node", bridge_path: Optional[str] = None):
        self.node_binary = node_binary
        self.bridge_path = Path(
            bridge_path or Path(__file__).resolve().parents[1] / "bridges" / "search_bridge.js"
        ).resolve()

    async def search(self, image: str, options: Dict[str, Any]) -> Dict[str, Any]:
        progress_reporter = options.get("_progressReporter")
        payload = {
            key: value
            for key, value in {**options, "image": image}.items()
            if not key.startswith("_")
        }
        process = await asyncio.create_subprocess_exec(
            self.node_binary,
            str(self.bridge_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        process.stdin.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        await process.stdin.drain()
        process.stdin.close()

        errors = []

        async def relay_stderr() -> None:
            while True:
                raw_line = await process.stderr.readline()
                if not raw_line:
                    return
                line = raw_line.decode("utf-8", errors="replace").rstrip()
                if line.startswith("@@PROGRESS@@"):
                    message = line.removeprefix("@@PROGRESS@@")
                    if progress_reporter:
                        await progress_reporter.raw_progress(
                            message,
                            str(options.get("progressWorkerId") or ""),
                            str(options.get("progressImageName") or image),
                        )
                    else:
                        print(message, file=sys.stderr, flush=True)
                elif line:
                    errors.append(line)

        stderr_task = asyncio.create_task(relay_stderr())
        stdout = await process.stdout.read()
        await process.wait()
        await stderr_task
        if process.returncode != 0:
            detail = "\n".join(errors).strip()
            raise RuntimeError(detail or f"Node search bridge exited with {process.returncode}")
        try:
            report = json.loads(stdout.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError("Node search bridge returned invalid JSON") from exc
        if not isinstance(report, dict):
            raise RuntimeError("Node search bridge JSON root must be an object")
        return report
