from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    capability: str
    actor: str
    status: str
    started_at: str
    completed_at: str
    input_hash: str | None
    summary: dict[str, Any]


class RunHistoryStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS portal_runs (
                    run_id TEXT PRIMARY KEY,
                    capability TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    completed_at TEXT NOT NULL,
                    input_hash TEXT,
                    summary_json TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS ix_portal_runs_started_at ON portal_runs(started_at DESC)"
            )

    def record(
        self,
        *,
        capability: str,
        actor: str,
        status: str,
        started_at: str,
        input_hash: str | None,
        summary: dict[str, Any],
    ) -> RunRecord:
        record = RunRecord(
            run_id=f"run-{uuid.uuid4().hex[:12]}",
            capability=capability,
            actor=actor,
            status=status,
            started_at=started_at,
            completed_at=utc_now(),
            input_hash=input_hash,
            summary=summary,
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO portal_runs (
                    run_id, capability, actor, status, started_at, completed_at, input_hash, summary_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.run_id,
                    record.capability,
                    record.actor,
                    record.status,
                    record.started_at,
                    record.completed_at,
                    record.input_hash,
                    json.dumps(record.summary, ensure_ascii=False, separators=(",", ":")),
                ),
            )
        return record

    def update_status(
        self,
        run_id: str,
        *,
        status: str,
        summary_patch: dict[str, Any] | None = None,
    ) -> RunRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT run_id, capability, actor, status, started_at, completed_at, input_hash, summary_json
                FROM portal_runs WHERE run_id = ?
                """,
                (run_id,),
            ).fetchone()
            if row is None:
                return None
            summary = json.loads(row["summary_json"])
            if summary_patch:
                summary.update(summary_patch)
            completed_at = utc_now()
            connection.execute(
                """
                UPDATE portal_runs
                SET status = ?, completed_at = ?, summary_json = ?
                WHERE run_id = ?
                """,
                (
                    status,
                    completed_at,
                    json.dumps(summary, ensure_ascii=False, separators=(",", ":")),
                    run_id,
                ),
            )
        return RunRecord(
            run_id=row["run_id"],
            capability=row["capability"],
            actor=row["actor"],
            status=status,
            started_at=row["started_at"],
            completed_at=completed_at,
            input_hash=row["input_hash"],
            summary=summary,
        )

    def recent(self, limit: int = 12) -> list[RunRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT run_id, capability, actor, status, started_at, completed_at, input_hash, summary_json
                FROM portal_runs
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def counts(self) -> dict[str, int]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS total FROM portal_runs GROUP BY status"
            ).fetchall()
        return {str(row["status"]): int(row["total"]) for row in rows}

    @staticmethod
    def _from_row(row: sqlite3.Row) -> RunRecord:
        return RunRecord(
            run_id=row["run_id"],
            capability=row["capability"],
            actor=row["actor"],
            status=row["status"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            input_hash=row["input_hash"],
            summary=json.loads(row["summary_json"]),
        )
