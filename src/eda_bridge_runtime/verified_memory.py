"""Lightweight, version-scoped Verified Memory (pure stdlib SQLite FTS5)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .protocol import utc_now

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


class VerifiedMemoryStore:
    """Stores compact, execution-verified EDA recipes and version pitfalls."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    memory_id TEXT NOT NULL UNIQUE,
                    eda TEXT NOT NULL,
                    version TEXT NOT NULL,
                    title TEXT NOT NULL,
                    note TEXT NOT NULL,
                    snippet TEXT NOT NULL,
                    job_id TEXT,
                    tags_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                    title, note, snippet, tags_json, version,
                    content='memories', content_rowid='id',
                    tokenize="unicode61 tokenchars '_'"
                )
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _rebuild_fts(self) -> None:
        self._conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('rebuild')")

    def remember(
        self,
        *,
        eda: str,
        title: str,
        note: str,
        version: str | None = None,
        snippet: str = "",
        job_id: str | None = None,
        tags: Sequence[str] = (),
    ) -> dict[str, Any]:
        clean_eda = str(eda or "").strip().lower()
        clean_title = str(title or "").strip()[:160]
        clean_note = str(note or "").strip()[:2000]
        clean_ver = str(version or "").strip()[:80]
        clean_snip = str(snippet or "").strip()[:4000]
        if not clean_eda or not clean_title or not clean_note:
            raise ValueError("eda, title, and note are required for verified memory")
        clean_tags = [str(t).strip() for t in tags if str(t).strip()][:12]
        seed = f"{clean_eda}\0{clean_ver}\0{clean_title.casefold()}"
        memory_id = "mem_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
        now = utc_now()

        with self._lock:
            existing = self._conn.execute(
                "SELECT created_at FROM memories WHERE memory_id = ?", (memory_id,)
            ).fetchone()
            created_at = str(existing["created_at"]) if existing else now
            self._conn.execute(
                """
                INSERT INTO memories(
                    memory_id, eda, version, title, note, snippet,
                    job_id, tags_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(memory_id) DO UPDATE SET
                    note = excluded.note,
                    snippet = CASE
                        WHEN excluded.snippet != '' THEN excluded.snippet
                        ELSE memories.snippet
                    END,
                    job_id = COALESCE(excluded.job_id, memories.job_id),
                    tags_json = excluded.tags_json,
                    updated_at = excluded.updated_at
                """,
                (
                    memory_id,
                    clean_eda,
                    clean_ver,
                    clean_title,
                    clean_note,
                    clean_snip,
                    job_id,
                    json.dumps(clean_tags, ensure_ascii=False),
                    created_at,
                    now,
                ),
            )
            self._rebuild_fts()
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM memories WHERE memory_id = ?", (memory_id,)
            ).fetchone()
            assert row is not None
            return self._row_to_dict(row)

    def search(
        self,
        query: str,
        *,
        eda: str | None = None,
        version: str | None = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        terms = list(dict.fromkeys(_TOKEN_RE.findall(query)))[:10]
        if not terms:
            return []
        clean_eda = str(eda or "").strip().lower() or None
        clean_ver = str(version or "").strip().casefold() or None
        expr = " OR ".join(f'"{t}"*' for t in terms)

        with self._lock:
            sql = """
                SELECT m.*, bm25(memories_fts, 8.0, 4.0, 2.0, 3.0, 1.0) AS rank
                FROM memories_fts
                JOIN memories m ON m.id = memories_fts.rowid
                WHERE memories_fts MATCH ?
            """
            params: list[Any] = [expr]
            if clean_eda:
                sql += " AND m.eda = ?"
                params.append(clean_eda)
            sql += " ORDER BY rank LIMIT ?"
            params.append(max(limit * 4, 12))
            try:
                rows = self._conn.execute(sql, params).fetchall()
            except sqlite3.Error:
                return []

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            score = float(row["rank"])
            row_ver = str(row["version"] or "").strip().casefold()
            if clean_ver and row_ver:
                if row_ver == clean_ver or clean_ver in row_ver or row_ver in clean_ver:
                    score -= 15.0
                else:
                    score += 8.0
            scored.append((score, self._row_to_dict(row)))
        scored.sort(key=lambda pair: pair[0])
        return [item for _, item in scored[:limit]]

    def list_recent(
        self, *, eda: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        clean_eda = str(eda or "").strip().lower() or None
        with self._lock:
            if clean_eda:
                rows = self._conn.execute(
                    "SELECT * FROM memories WHERE eda = ? ORDER BY updated_at DESC LIMIT ?",
                    (clean_eda, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE memory_id = ?", (memory_id,)
            )
            if cur.rowcount > 0:
                self._rebuild_fts()
                self._conn.commit()
                return True
            return False

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        try:
            tags = json.loads(row["tags_json"])
        except ValueError:
            tags = []
        return {
            "memory_id": row["memory_id"],
            "eda": row["eda"],
            "version": row["version"] or None,
            "title": row["title"],
            "note": row["note"],
            "snippet": row["snippet"] or None,
            "verified_by_job_id": row["job_id"],
            "tags": tags if isinstance(tags, list) else [],
            "source_kind": "verified_memory",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
