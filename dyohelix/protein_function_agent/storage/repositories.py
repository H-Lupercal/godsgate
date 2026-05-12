from __future__ import annotations

import json
import threading
from typing import Any

from protein_function_agent.models.schemas import FinalReport, now_utc
from protein_function_agent.storage.db import connect


class SQLiteRunRepository:
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path
        self._lock = threading.Lock()
        with connect(self.database_path):
            pass

    def create(self, run_id: str, status: str = "queued") -> None:
        now = now_utc()
        with self._lock, connect(self.database_path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO runs (run_id, status, created_at, updated_at, report_json, error) "
                "VALUES (?, ?, ?, ?, NULL, NULL)",
                (run_id, status, now, now),
            )
            connection.commit()

    def update_status(self, run_id: str, status: str, error: str | None = None) -> None:
        with self._lock, connect(self.database_path) as connection:
            connection.execute(
                "UPDATE runs SET status = ?, updated_at = ?, error = COALESCE(?, error) WHERE run_id = ?",
                (status, now_utc(), error, run_id),
            )
            connection.commit()

    def store_report(self, report: FinalReport) -> None:
        with self._lock, connect(self.database_path) as connection:
            connection.execute(
                "UPDATE runs SET status = ?, updated_at = ?, report_json = ?, error = NULL WHERE run_id = ?",
                (report.status, now_utc(), json.dumps(report.to_dict()), report.run_id),
            )
            connection.commit()

    def get(self, run_id: str) -> dict[str, Any] | None:
        with self._lock, connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        report = json.loads(row["report_json"]) if row["report_json"] else None
        return {
            "run_id": row["run_id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "report": report,
            "error": row["error"],
        }

    def list(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock, connect(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_row_summary(row) for row in rows]

    def delete(self, run_id: str) -> bool:
        with self._lock, connect(self.database_path) as connection:
            cursor = connection.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
            connection.commit()
        return cursor.rowcount > 0

    def create_batch(
        self,
        *,
        batch_id: str,
        submitted_inputs: list[dict[str, Any]],
        run_ids: list[str],
        options: dict[str, Any],
        status: str = "queued",
    ) -> None:
        now = now_utc()
        with self._lock, connect(self.database_path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO batches "
                "(batch_id, status, created_at, updated_at, submitted_inputs_json, run_ids_json, options_json, error) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                (
                    batch_id,
                    status,
                    now,
                    now,
                    json.dumps(submitted_inputs),
                    json.dumps(run_ids),
                    json.dumps(options),
                ),
            )
            connection.commit()

    def update_batch_status(self, batch_id: str, status: str, error: str | None = None) -> None:
        with self._lock, connect(self.database_path) as connection:
            connection.execute(
                "UPDATE batches SET status = ?, updated_at = ?, error = COALESCE(?, error) WHERE batch_id = ?",
                (status, now_utc(), error, batch_id),
            )
            connection.commit()

    def get_batch(self, batch_id: str) -> dict[str, Any] | None:
        with self._lock, connect(self.database_path) as connection:
            row = connection.execute("SELECT * FROM batches WHERE batch_id = ?", (batch_id,)).fetchone()
        return _batch_row(row) if row else None


class InMemoryRunRepository:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}
        self._batches: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def create(self, run_id: str, status: str = "queued") -> None:
        now = now_utc()
        with self._lock:
            self._items[run_id] = {
                "run_id": run_id,
                "status": status,
                "created_at": now,
                "updated_at": now,
                "report": None,
                "error": None,
            }

    def update_status(self, run_id: str, status: str, error: str | None = None) -> None:
        with self._lock:
            item = self._items.get(run_id)
            if item is None:
                return
            item["status"] = status
            item["updated_at"] = now_utc()
            if error is not None:
                item["error"] = error

    def store_report(self, report: FinalReport) -> None:
        with self._lock:
            item = self._items.get(report.run_id)
            if item is None:
                return
            item["status"] = report.status
            item["updated_at"] = now_utc()
            item["report"] = report.to_dict()
            item["error"] = None

    def get(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._items.get(run_id)
            return dict(item) if item else None

    def list(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock:
            items = sorted(
                self._items.values(),
                key=lambda item: item["updated_at"],
                reverse=True,
            )
            return [_item_summary(item) for item in items[:limit]]

    def delete(self, run_id: str) -> bool:
        with self._lock:
            return self._items.pop(run_id, None) is not None

    def create_batch(
        self,
        *,
        batch_id: str,
        submitted_inputs: list[dict[str, Any]],
        run_ids: list[str],
        options: dict[str, Any],
        status: str = "queued",
    ) -> None:
        now = now_utc()
        with self._lock:
            self._batches[batch_id] = {
                "batch_id": batch_id,
                "status": status,
                "created_at": now,
                "updated_at": now,
                "submitted_inputs": submitted_inputs,
                "run_ids": run_ids,
                "options": options,
                "error": None,
            }

    def update_batch_status(self, batch_id: str, status: str, error: str | None = None) -> None:
        with self._lock:
            batch = self._batches[batch_id]
            batch["status"] = status
            batch["updated_at"] = now_utc()
            if error is not None:
                batch["error"] = error

    def get_batch(self, batch_id: str) -> dict[str, Any] | None:
        with self._lock:
            batch = self._batches.get(batch_id)
            return dict(batch) if batch else None


def _row_summary(row: Any) -> dict[str, Any]:
    report = json.loads(row["report_json"]) if row["report_json"] else None
    return {
        "run_id": row["run_id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "error": row["error"],
        "sample_summary": report.get("sample_summary") if report else None,
        "closest_known_match": report.get("closest_known_match") if report else None,
        "confidence_by_kind": report.get("confidence_by_kind") if report else None,
    }


def _batch_row(row: Any) -> dict[str, Any]:
    return {
        "batch_id": row["batch_id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "submitted_inputs": json.loads(row["submitted_inputs_json"]),
        "run_ids": json.loads(row["run_ids_json"]),
        "options": json.loads(row["options_json"]) if row["options_json"] else {},
        "error": row["error"],
    }


def _item_summary(item: dict[str, Any]) -> dict[str, Any]:
    report = item.get("report")
    return {
        "run_id": item["run_id"],
        "status": item["status"],
        "created_at": item["created_at"],
        "updated_at": item["updated_at"],
        "error": item.get("error"),
        "sample_summary": report.get("sample_summary") if report else None,
        "closest_known_match": report.get("closest_known_match") if report else None,
        "confidence_by_kind": report.get("confidence_by_kind") if report else None,
    }
