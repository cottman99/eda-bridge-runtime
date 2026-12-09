"""Client-side SQLite index for active jobs and reversible patches."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .protocol import new_id, utc_now
from .resources import runtime_home


def default_jobs_index_path() -> Path:
    return runtime_home() / "jobs-index.sqlite3"


class JobIndex:
    """Client-side SQLite mapping job_id -> connection/status and patch_id -> rollback metadata."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_jobs_index_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                connection_id TEXT NOT NULL,
                eda TEXT NOT NULL,
                mode TEXT NOT NULL,
                remote_job_id TEXT,
                patch_id TEXT,
                status TEXT NOT NULL,
                stage TEXT,
                percent REAL,
                elapsed_seconds REAL,
                progress_json TEXT,
                result_json TEXT,
                error_json TEXT,
                artifacts_json TEXT,
                stage_dir TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS jobs_updated_idx ON jobs(updated_at DESC);
            CREATE INDEX IF NOT EXISTS jobs_remote_idx ON jobs(remote_job_id);
            CREATE TABLE IF NOT EXISTS patches (
                patch_id TEXT PRIMARY KEY,
                job_id TEXT,
                connection_id TEXT NOT NULL,
                eda TEXT NOT NULL,
                rollback_mode TEXT,
                rollback_scope TEXT,
                rollback_warning TEXT,
                branch_name TEXT,
                rolled_back INTEGER NOT NULL DEFAULT 0,
                rollback_detail TEXT,
                target_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS patches_updated_idx ON patches(updated_at DESC);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def record_job(
        self,
        *,
        connection_id: str,
        eda: str,
        mode: str,
        status: str,
        job_id: str | None = None,
        remote_job_id: str | None = None,
        patch_id: str | None = None,
        stage: str | None = None,
        percent: float | None = None,
        elapsed_seconds: float | None = None,
        progress: Any = None,
        result: Any = None,
        error: Mapping[str, Any] | None = None,
        artifacts: list[Any] | None = None,
        stage_dir: str | None = None,
    ) -> dict[str, Any]:
        jid = str(job_id or remote_job_id or new_id("job"))
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO jobs (
                    job_id, connection_id, eda, mode, remote_job_id, patch_id, status,
                    stage, percent, elapsed_seconds, progress_json, result_json,
                    error_json, artifacts_json, stage_dir, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    connection_id = excluded.connection_id,
                    eda = excluded.eda,
                    mode = excluded.mode,
                    remote_job_id = COALESCE(excluded.remote_job_id, jobs.remote_job_id),
                    patch_id = COALESCE(excluded.patch_id, jobs.patch_id),
                    status = excluded.status,
                    stage = COALESCE(excluded.stage, jobs.stage),
                    percent = COALESCE(excluded.percent, jobs.percent),
                    elapsed_seconds = COALESCE(excluded.elapsed_seconds, jobs.elapsed_seconds),
                    progress_json = COALESCE(excluded.progress_json, jobs.progress_json),
                    result_json = COALESCE(excluded.result_json, jobs.result_json),
                    error_json = COALESCE(excluded.error_json, jobs.error_json),
                    artifacts_json = COALESCE(excluded.artifacts_json, jobs.artifacts_json),
                    stage_dir = COALESCE(excluded.stage_dir, jobs.stage_dir),
                    updated_at = excluded.updated_at
                WHERE jobs.status NOT IN ('completed', 'failed', 'cancelled', 'rolled_back')
                """,
                (
                    jid,
                    connection_id,
                    eda,
                    mode,
                    remote_job_id,
                    patch_id,
                    status,
                    stage,
                    percent,
                    elapsed_seconds,
                    json.dumps(progress, ensure_ascii=False) if progress is not None else None,
                    json.dumps(result, ensure_ascii=False) if result is not None else None,
                    json.dumps(dict(error), ensure_ascii=False) if error is not None else None,
                    json.dumps(artifacts, ensure_ascii=False) if artifacts is not None else None,
                    stage_dir,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            rec = self.get_job(jid)
            assert rec is not None
            return rec

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        stage: str | None = None,
        percent: float | None = None,
        elapsed_seconds: float | None = None,
        progress: Any = None,
        result: Any = None,
        error: Mapping[str, Any] | None = None,
        artifacts: list[Any] | None = None,
        remote_job_id: str | None = None,
        patch_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            existing = self.get_job(job_id)
            if existing is None:
                raise KeyError(f"unknown job_id: {job_id}")
            if existing["status"] in {"completed", "failed", "cancelled", "rolled_back"}:
                return existing
            now = utc_now()
            self._conn.execute(
                """
                UPDATE jobs SET
                    status = COALESCE(?, status),
                    stage = COALESCE(?, stage),
                    percent = COALESCE(?, percent),
                    elapsed_seconds = COALESCE(?, elapsed_seconds),
                    progress_json = COALESCE(?, progress_json),
                    result_json = COALESCE(?, result_json),
                    error_json = COALESCE(?, error_json),
                    artifacts_json = COALESCE(?, artifacts_json),
                    remote_job_id = COALESCE(?, remote_job_id),
                    patch_id = COALESCE(?, patch_id),
                    updated_at = ?
                WHERE job_id = ?
                """,
                (
                    status,
                    stage,
                    percent,
                    elapsed_seconds,
                    json.dumps(progress, ensure_ascii=False) if progress is not None else None,
                    json.dumps(result, ensure_ascii=False) if result is not None else None,
                    json.dumps(dict(error), ensure_ascii=False) if error is not None else None,
                    json.dumps(artifacts, ensure_ascii=False) if artifacts is not None else None,
                    remote_job_id,
                    patch_id,
                    now,
                    job_id,
                ),
            )
            self._conn.commit()
            updated = self.get_job(job_id)
            assert updated is not None
            return updated

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            rec = self._job_row(row)
            if rec.get("patch_id"):
                patch = self.get_patch(str(rec["patch_id"]))
                if patch is not None:
                    rec["rollback_mode"] = patch.get("rollback_mode")
                    rec["rollback_scope"] = patch.get("rollback_scope")
                    rec["rollback_warning"] = patch.get("rollback_warning")
                    rec["branch_name"] = patch.get("branch_name")
                    rec["rolled_back"] = patch.get("rolled_back", False)
            return rec

    def find_by_remote_job_id(self, remote_job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT job_id FROM jobs WHERE remote_job_id = ?", (remote_job_id,)
            ).fetchone()
            return self.get_job(str(row["job_id"])) if row is not None else None

    def list_recent(
        self, *, limit: int = 30, connection_id: str | None = None
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock:
            if connection_id:
                rows = self._conn.execute(
                    "SELECT job_id FROM jobs WHERE connection_id = ? "
                    "ORDER BY updated_at DESC LIMIT ?",
                    (connection_id, bounded),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT job_id FROM jobs ORDER BY updated_at DESC LIMIT ?",
                    (bounded,),
                ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                item = self.get_job(str(row["job_id"]))
                if item is not None:
                    out.append(item)
            return out

    def list_active(self, *, limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT job_id FROM jobs
                WHERE status IN ('accepted', 'queued', 'running', 'cancellation_requested')
                ORDER BY updated_at DESC LIMIT ?
                """,
                (bounded,),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                item = self.get_job(str(row["job_id"]))
                if item is not None:
                    out.append(item)
            return out

    def record_patch(
        self,
        *,
        patch_id: str,
        connection_id: str,
        eda: str,
        job_id: str | None = None,
        rollback_mode: str | None = None,
        rollback_scope: str | None = None,
        rollback_warning: str | None = None,
        branch_name: str | None = None,
        target: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO patches (
                    patch_id, job_id, connection_id, eda, rollback_mode, rollback_scope,
                    rollback_warning, branch_name, rolled_back, rollback_detail,
                    target_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?, ?)
                ON CONFLICT(patch_id) DO UPDATE SET
                    job_id = COALESCE(excluded.job_id, patches.job_id),
                    rollback_mode = COALESCE(excluded.rollback_mode, patches.rollback_mode),
                    rollback_scope = COALESCE(excluded.rollback_scope, patches.rollback_scope),
                    rollback_warning = COALESCE(
                        excluded.rollback_warning, patches.rollback_warning
                    ),
                    branch_name = COALESCE(excluded.branch_name, patches.branch_name),
                    target_json = COALESCE(excluded.target_json, patches.target_json),
                    updated_at = excluded.updated_at
                """,
                (
                    patch_id,
                    job_id,
                    connection_id,
                    eda,
                    rollback_mode,
                    rollback_scope,
                    rollback_warning,
                    branch_name,
                    json.dumps(dict(target), ensure_ascii=False) if target is not None else None,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            rec = self.get_patch(patch_id)
            assert rec is not None
            return rec

    def get_patch(self, patch_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM patches WHERE patch_id = ?", (patch_id,)
            ).fetchone()
            return self._patch_row(row) if row is not None else None

    def mark_patch_rolled_back(self, patch_id: str, *, detail: str = "") -> dict[str, Any] | None:
        now = utc_now()
        with self._lock:
            row = self._conn.execute(
                "SELECT job_id FROM patches WHERE patch_id = ?", (patch_id,)
            ).fetchone()
            if row is None:
                return None
            self._conn.execute(
                """
                UPDATE patches
                SET rolled_back = 1, rollback_detail = ?, updated_at = ?
                WHERE patch_id = ?
                """,
                (detail, now, patch_id),
            )
            if row["job_id"]:
                self._conn.execute(
                    "UPDATE jobs SET status = 'rolled_back', updated_at = ? WHERE job_id = ?",
                    (now, row["job_id"]),
                )
            self._conn.commit()
            return self.get_patch(patch_id)

    @staticmethod
    def _job_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "job_id": row["job_id"],
            "connection_id": row["connection_id"],
            "eda": row["eda"],
            "mode": row["mode"],
            "remote_job_id": row["remote_job_id"],
            "patch_id": row["patch_id"],
            "status": row["status"],
            "stage": row["stage"],
            "percent": row["percent"],
            "elapsed_seconds": row["elapsed_seconds"],
            "progress": json.loads(row["progress_json"]) if row["progress_json"] else None,
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error": json.loads(row["error_json"]) if row["error_json"] else None,
            "artifacts": json.loads(row["artifacts_json"]) if row["artifacts_json"] else None,
            "stage_dir": row["stage_dir"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _patch_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "patch_id": row["patch_id"],
            "job_id": row["job_id"],
            "connection_id": row["connection_id"],
            "eda": row["eda"],
            "rollback_mode": row["rollback_mode"],
            "rollback_scope": row["rollback_scope"],
            "rollback_warning": row["rollback_warning"],
            "branch_name": row["branch_name"],
            "rolled_back": bool(row["rolled_back"]),
            "rollback_detail": row["rollback_detail"],
            "target": json.loads(row["target_json"]) if row["target_json"] else {},
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
