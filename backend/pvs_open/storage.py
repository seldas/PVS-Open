"""Lightweight SQLite WAL storage for API caching and persisted pharmacovigilance studies."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StudyStore:
    """SQLite-backed store for openFDA response cache and saved analysis studies."""

    def __init__(self, db_path: Path, cache_ttl_seconds: int = 3600) -> None:
        self.db_path = db_path
        self.cache_ttl_seconds = cache_ttl_seconds
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    cache_key TEXT PRIMARY KEY,
                    endpoint TEXT NOT NULL,
                    query_signature TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_api_cache_created
                    ON api_cache (created_at);

                CREATE TABLE IF NOT EXISTS studies (
                    id TEXT PRIMARY KEY,
                    study_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    drug TEXT,
                    event_pt TEXT,
                    filters_json TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    parent_study_id TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_studies_created
                    ON studies (created_at DESC);
                """
            )
            # Safe schema upgrade for existing databases created in v0.1
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(studies)").fetchall()}
            if "parent_study_id" not in cols:
                conn.execute("ALTER TABLE studies ADD COLUMN parent_study_id TEXT")

    @staticmethod
    def _make_cache_key(endpoint: str, query_signature: str) -> str:
        digest = hashlib.sha256(f"{endpoint}|{query_signature}".encode("utf-8")).hexdigest()
        return digest

    def get_cached(self, endpoint: str, query_signature: str) -> dict[str, Any] | None:
        key = self._make_cache_key(endpoint, query_signature)
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, created_at FROM api_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            if (now - float(row["created_at"])) > self.cache_ttl_seconds:
                conn.execute("DELETE FROM api_cache WHERE cache_key = ?", (key,))
                return None
            return json.loads(row["payload_json"])

    def set_cached(self, endpoint: str, query_signature: str, payload: dict[str, Any]) -> None:
        key = self._make_cache_key(endpoint, query_signature)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO api_cache
                    (cache_key, endpoint, query_signature, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (key, endpoint, query_signature, json.dumps(payload), time.time()),
            )

    def clear_expired_cache(self) -> int:
        cutoff = time.time() - self.cache_ttl_seconds
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM api_cache WHERE created_at < ?", (cutoff,))
            return cur.rowcount

    def prune_cache(self, max_entries: int = 2000) -> int:
        """Delete expired cache entries and cap total cached rows to bound SQLite growth."""
        cutoff = time.time() - self.cache_ttl_seconds
        with self._connect() as conn:
            cur1 = conn.execute("DELETE FROM api_cache WHERE created_at < ?", (cutoff,))
            removed = cur1.rowcount
            if max_entries > 0:
                cur2 = conn.execute(
                    """
                    DELETE FROM api_cache
                    WHERE cache_key IN (
                        SELECT cache_key FROM api_cache
                        ORDER BY created_at DESC
                        LIMIT -1 OFFSET ?
                    )
                    """,
                    (max_entries,),
                )
                removed += cur2.rowcount
            return removed

    def clear_all_cache(self, vacuum: bool = True) -> dict[str, Any]:
        """Clear all cached openFDA API responses and optionally reclaim disk space."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM api_cache")
            cleared = cur.rowcount
        if vacuum:
            conn = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None)
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                conn.execute("VACUUM;")
            finally:
                conn.close()
        return {
            "cleared_entries": cleared,
            "db_size_bytes": self.db_size_bytes(),
        }

    def prune_old_studies(self, max_age_seconds: int = 86400, max_count: int = 500) -> int:
        """Prune old ephemeral studies (used in Cloud Demo Mode to keep disk usage bounded)."""
        cutoff_iso = datetime.fromtimestamp(time.time() - max_age_seconds, tz=timezone.utc).isoformat()
        with self._connect() as conn:
            cur1 = conn.execute("DELETE FROM studies WHERE created_at < ?", (cutoff_iso,))
            removed = cur1.rowcount
            if max_count > 0:
                cur2 = conn.execute(
                    """
                    DELETE FROM studies
                    WHERE id IN (
                        SELECT id FROM studies
                        ORDER BY created_at DESC
                        LIMIT -1 OFFSET ?
                    )
                    """,
                    (max_count,),
                )
                removed += cur2.rowcount
            return removed

    def db_size_bytes(self) -> int:
        """Return total on-disk bytes used by the SQLite database and WAL/SHM sidecar files."""
        total = 0
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{self.db_path}{suffix}")
            try:
                if p.is_file():
                    total += p.stat().st_size
            except OSError:
                pass
        return total

    def save_study(
        self,
        study_type: str,
        title: str,
        drug: str | None,
        event_pt: str | None,
        filters: dict[str, Any],
        summary: dict[str, Any],
        payload: dict[str, Any],
        parent_study_id: str | None = None,
    ) -> dict[str, Any]:
        study_id = f"std_{uuid.uuid4().hex[:10]}"
        created_at = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO studies
                    (id, study_type, title, drug, event_pt, filters_json, summary_json, payload_json, parent_study_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    study_id,
                    study_type,
                    title,
                    drug,
                    event_pt,
                    json.dumps(filters),
                    json.dumps(summary),
                    json.dumps(payload),
                    parent_study_id,
                    created_at,
                ),
            )
        return {
            "id": study_id,
            "study_type": study_type,
            "title": title,
            "drug": drug,
            "event_pt": event_pt,
            "filters": filters,
            "summary": summary,
            "parent_study_id": parent_study_id,
            "created_at": created_at,
        }

    def list_studies(self, limit: int = 50, study_type: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if study_type:
                rows = conn.execute(
                    """
                    SELECT id, study_type, title, drug, event_pt, filters_json, summary_json, parent_study_id, created_at
                    FROM studies
                    WHERE study_type = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (study_type, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, study_type, title, drug, event_pt, filters_json, summary_json, parent_study_id, created_at
                    FROM studies
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()

        return [
            {
                "id": r["id"],
                "study_type": r["study_type"],
                "title": r["title"],
                "drug": r["drug"],
                "event_pt": r["event_pt"],
                "filters": json.loads(r["filters_json"]),
                "summary": json.loads(r["summary_json"]),
                "parent_study_id": r["parent_study_id"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def get_study(self, study_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM studies WHERE id = ?",
                (study_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                "id": row["id"],
                "study_type": row["study_type"],
                "title": row["title"],
                "drug": row["drug"],
                "event_pt": row["event_pt"],
                "filters": json.loads(row["filters_json"]),
                "summary": json.loads(row["summary_json"]),
                "payload": json.loads(row["payload_json"]),
                "parent_study_id": row["parent_study_id"],
                "created_at": row["created_at"],
            }

    def delete_study(self, study_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM studies WHERE id = ?", (study_id,))
            return cur.rowcount > 0

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            study_count = conn.execute("SELECT COUNT(*) FROM studies").fetchone()[0]
            cache_count = conn.execute("SELECT COUNT(*) FROM api_cache").fetchone()[0]
            by_type = {
                r["study_type"]: r["cnt"]
                for r in conn.execute(
                    "SELECT study_type, COUNT(*) as cnt FROM studies GROUP BY study_type"
                ).fetchall()
            }
        return {
            "db_path": str(self.db_path),
            "db_size_bytes": self.db_size_bytes(),
            "total_studies": study_count,
            "studies_by_type": by_type,
            "cached_queries": cache_count,
        }
