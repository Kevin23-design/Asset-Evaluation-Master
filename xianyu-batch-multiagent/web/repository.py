import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _loads(value: Optional[str], fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return fallback


class Repository:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    config_path TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    meta_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS task_images (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT,
                    valuation_price REAL,
                    valuation_note TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS progress_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    timestamp TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    level TEXT NOT NULL,
                    worker_id TEXT,
                    image TEXT,
                    message TEXT NOT NULL,
                    completed INTEGER,
                    total INTEGER,
                    agent_role TEXT,
                    agent_id TEXT,
                    agent_state TEXT
                );
                CREATE TABLE IF NOT EXISTS official_price_runs (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    image_id TEXT NOT NULL REFERENCES task_images(id) ON DELETE CASCADE,
                    status TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT,
                    selected INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    completed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_images_task ON task_images(task_id, position);
                CREATE INDEX IF NOT EXISTS idx_events_task ON progress_events(task_id, id);
                CREATE INDEX IF NOT EXISTS idx_official_image ON official_price_runs(image_id, created_at);
                """
            )
            event_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(progress_events)").fetchall()
            }
            for column in ("agent_role", "agent_id", "agent_state"):
                if column not in event_columns:
                    connection.execute(f"ALTER TABLE progress_events ADD COLUMN {column} TEXT")
            connection.execute(
                "UPDATE tasks SET status = 'interrupted', updated_at = ? "
                "WHERE status IN ('queued', 'running')",
                (utc_now(),),
            )
            connection.execute(
                "UPDATE official_price_runs SET status = 'interrupted', completed_at = ? "
                "WHERE status IN ('queued', 'running')",
                (utc_now(),),
            )

    def create_task(
        self,
        task_id: str,
        name: str,
        config_path: str,
        options: Dict[str, Any],
        images: Iterable[Dict[str, str]],
    ) -> None:
        now = utc_now()
        with self._write_lock, self._connection() as connection:
            connection.execute(
                "INSERT INTO tasks VALUES (?, ?, 'queued', ?, ?, NULL, NULL, ?, ?, NULL)",
                (task_id, name, config_path, json.dumps(options, ensure_ascii=False), now, now),
            )
            connection.executemany(
                """INSERT INTO task_images
                (id, task_id, original_name, stored_path, position, status, result_json,
                 valuation_price, valuation_note, updated_at)
                VALUES (?, ?, ?, ?, ?, 'queued', NULL, NULL, '', ?)""",
                [
                    (image["id"], task_id, image["original_name"], image["stored_path"], index, now)
                    for index, image in enumerate(images)
                ],
            )

    def set_task_status(
        self,
        task_id: str,
        status: str,
        *,
        error: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        now = utc_now()
        completed_at = now if status in {"completed", "failed", "interrupted"} else None
        with self._write_lock, self._connection() as connection:
            connection.execute(
                """UPDATE tasks SET status = ?, error = ?, meta_json = COALESCE(?, meta_json),
                updated_at = ?, completed_at = COALESCE(?, completed_at) WHERE id = ?""",
                (
                    status,
                    error,
                    json.dumps(meta, ensure_ascii=False) if meta is not None else None,
                    now,
                    completed_at,
                    task_id,
                ),
            )

    def reset_task(self, task_id: str) -> None:
        now = utc_now()
        with self._write_lock, self._connection() as connection:
            connection.execute(
                """UPDATE tasks SET status = 'queued', error = NULL, meta_json = NULL,
                updated_at = ?, completed_at = NULL WHERE id = ?""",
                (now, task_id),
            )
            connection.execute(
                """UPDATE task_images SET status = 'queued', result_json = NULL, updated_at = ?
                WHERE task_id = ?""",
                (now, task_id),
            )

    def save_image_result(self, task_id: str, stored_path: str, result: Dict[str, Any]) -> None:
        with self._write_lock, self._connection() as connection:
            connection.execute(
                """UPDATE task_images SET status = ?, result_json = ?, updated_at = ?
                WHERE task_id = ? AND stored_path = ?""",
                (
                    result.get("status", "failed"),
                    json.dumps(result, ensure_ascii=False),
                    utc_now(),
                    task_id,
                    str(Path(stored_path).resolve()),
                ),
            )

    def set_image_status(self, task_id: str, stored_path: str, status: str) -> None:
        with self._write_lock, self._connection() as connection:
            connection.execute(
                """UPDATE task_images SET status = ?, updated_at = ?
                WHERE task_id = ? AND stored_path = ?""",
                (status, utc_now(), task_id, str(Path(stored_path).resolve())),
            )

    def add_event(self, task_id: str, event: Dict[str, Any]) -> int:
        with self._write_lock, self._connection() as connection:
            cursor = connection.execute(
                """INSERT INTO progress_events
                (task_id, timestamp, phase, level, worker_id, image, message, completed, total,
                 agent_role, agent_id, agent_state)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task_id,
                    event.get("timestamp") or utc_now(),
                    event.get("phase") or "system",
                    event.get("level") or "info",
                    event.get("worker_id"),
                    event.get("image"),
                    str(event.get("message") or ""),
                    event.get("completed"),
                    event.get("total"),
                    event.get("agent_role"),
                    event.get("agent_id"),
                    event.get("agent_state"),
                ),
            )
            return int(cursor.lastrowid)

    def list_events(self, task_id: str, after_id: int = 0) -> List[Dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM progress_events WHERE task_id = ? AND id > ? ORDER BY id LIMIT 500",
                (task_id, after_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_tasks(self) -> List[Dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT t.*, COUNT(i.id) AS image_count,
                SUM(CASE WHEN i.status IN ('completed', 'failed') THEN 1 ELSE 0 END) AS finished_count
                FROM tasks t LEFT JOIN task_images i ON i.task_id = t.id
                GROUP BY t.id ORDER BY t.created_at DESC"""
            ).fetchall()
        return [self._task_row(row) for row in rows]

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._connection() as connection:
            task = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if not task:
                return None
            images = connection.execute(
                "SELECT * FROM task_images WHERE task_id = ? ORDER BY position", (task_id,)
            ).fetchall()
            runs = connection.execute(
                "SELECT * FROM official_price_runs WHERE task_id = ? ORDER BY created_at DESC",
                (task_id,),
            ).fetchall()
        result = self._task_row(task)
        by_image: Dict[str, List[Dict[str, Any]]] = {}
        for row in runs:
            run = self._official_row(row)
            by_image.setdefault(run["image_id"], []).append(run)
        result["images"] = []
        for row in images:
            image = dict(row)
            image["result"] = _loads(image.pop("result_json"), None)
            image["official_price_runs"] = by_image.get(image["id"], [])
            result["images"].append(image)
        result["image_count"] = len(images)
        result["finished_count"] = sum(
            image["status"] in {"completed", "failed"} for image in result["images"]
        )
        return result

    def get_image(self, task_id: str, image_id: str) -> Optional[Dict[str, Any]]:
        task = self.get_task(task_id)
        if not task:
            return None
        return next((image for image in task["images"] if image["id"] == image_id), None)

    def save_valuation(self, task_id: str, image_id: str, price: Any, note: str) -> bool:
        with self._write_lock, self._connection() as connection:
            cursor = connection.execute(
                """UPDATE task_images SET valuation_price = ?, valuation_note = ?, updated_at = ?
                WHERE task_id = ? AND id = ?""",
                (price, note, utc_now(), task_id, image_id),
            )
            return cursor.rowcount > 0

    def create_official_run(
        self, run_id: str, task_id: str, image_id: str, request: Dict[str, Any]
    ) -> None:
        with self._write_lock, self._connection() as connection:
            connection.execute(
                """INSERT INTO official_price_runs
                (id, task_id, image_id, status, request_json, created_at)
                VALUES (?, ?, ?, 'queued', ?, ?)""",
                (run_id, task_id, image_id, json.dumps(request, ensure_ascii=False), utc_now()),
            )

    def finish_official_run(
        self, run_id: str, status: str, result: Optional[Dict[str, Any]], error: str = ""
    ) -> None:
        with self._write_lock, self._connection() as connection:
            connection.execute(
                """UPDATE official_price_runs SET status = ?, result_json = ?, error = ?,
                completed_at = ? WHERE id = ?""",
                (
                    status,
                    json.dumps(result, ensure_ascii=False) if result is not None else None,
                    error or None,
                    utc_now(),
                    run_id,
                ),
            )

    def start_official_run(self, run_id: str) -> None:
        with self._write_lock, self._connection() as connection:
            connection.execute(
                """UPDATE official_price_runs SET status = 'running', error = NULL,
                completed_at = NULL WHERE id = ?""",
                (run_id,),
            )

    def select_official_run(self, task_id: str, image_id: str, run_id: str) -> bool:
        with self._write_lock, self._connection() as connection:
            connection.execute(
                "UPDATE official_price_runs SET selected = 0 WHERE task_id = ? AND image_id = ?",
                (task_id, image_id),
            )
            cursor = connection.execute(
                """UPDATE official_price_runs SET selected = 1
                WHERE id = ? AND task_id = ? AND image_id = ?""",
                (run_id, task_id, image_id),
            )
            return cursor.rowcount > 0

    @staticmethod
    def _task_row(row: sqlite3.Row) -> Dict[str, Any]:
        value = dict(row)
        value["options"] = _loads(value.pop("options_json", "{}"), {})
        value["meta"] = _loads(value.pop("meta_json", None), {})
        return value

    @staticmethod
    def _official_row(row: sqlite3.Row) -> Dict[str, Any]:
        value = dict(row)
        value["request"] = _loads(value.pop("request_json", "{}"), {})
        value["result"] = _loads(value.pop("result_json", None), None)
        value["selected"] = bool(value["selected"])
        return value
