"""SQLite persistence layer for deduplicating posts and tracking bot health."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from .models import Post


class StateStore:
    """Stores seen post IDs and account fetch status in SQLite."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS seen_posts (
                    unique_key TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    account TEXT NOT NULL,
                    post_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    published_at TEXT,
                    seen_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS account_state (
                    account_key TEXT PRIMARY KEY,
                    initialized INTEGER NOT NULL DEFAULT 0,
                    last_success_at TEXT,
                    last_strategy TEXT,
                    last_error TEXT
                );
                """
            )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> StateStore:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def is_seen(self, post: Post) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM seen_posts WHERE unique_key = ?",
            (post.unique_key,),
        ).fetchone()
        return row is not None

    def mark_seen(self, post: Post) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO seen_posts
                    (unique_key, platform, account, post_id, url, published_at, seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    post.unique_key,
                    post.platform.value,
                    post.account.lower(),
                    post.post_id,
                    post.url,
                    post.published_iso(),
                    self._now_iso(),
                ),
            )

    def mark_many_seen(self, posts: Iterable[Post]) -> int:
        now = self._now_iso()
        rows = [
            (
                p.unique_key,
                p.platform.value,
                p.account.lower(),
                p.post_id,
                p.url,
                p.published_iso(),
                now,
            )
            for p in posts
        ]
        if not rows:
            return 0
        with self._conn:
            cur = self._conn.executemany(
                """
                INSERT OR IGNORE INTO seen_posts
                    (unique_key, platform, account, post_id, url, published_at, seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            return cur.rowcount

    def filter_new_posts(self, posts: Iterable[Post]) -> list[Post]:
        return [p for p in posts if not self.is_seen(p)]

    def is_account_initialized(self, platform: str, handle: str) -> bool:
        key = f"{platform}:{handle.lower()}"
        row = self._conn.execute(
            "SELECT initialized FROM account_state WHERE account_key = ?",
            (key,),
        ).fetchone()
        return bool(row and row["initialized"])

    def record_fetch_success(
        self,
        platform: str,
        handle: str,
        strategy: str,
        *,
        mark_initialized: bool = True,
    ) -> None:
        key = f"{platform}:{handle.lower()}"
        now = self._now_iso()
        init_val = 1 if mark_initialized else 0
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO account_state (account_key, initialized, last_success_at, last_strategy, last_error)
                VALUES (?, ?, ?, ?, NULL)
                ON CONFLICT(account_key) DO UPDATE SET
                    initialized = MAX(initialized, excluded.initialized),
                    last_success_at = excluded.last_success_at,
                    last_strategy = excluded.last_strategy,
                    last_error = NULL
                """,
                (key, init_val, now, strategy),
            )

    def record_fetch_error(self, platform: str, handle: str, error: str) -> None:
        key = f"{platform}:{handle.lower()}"
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO account_state (account_key, initialized, last_error)
                VALUES (?, 0, ?)
                ON CONFLICT(account_key) DO UPDATE SET
                    last_error = excluded.last_error
                """,
                (key, error[:1000]),
            )

    def get_account_state(self, platform: str, handle: str) -> dict[str, object] | None:
        key = f"{platform}:{handle.lower()}"
        row = self._conn.execute(
            "SELECT * FROM account_state WHERE account_key = ?",
            (key,),
        ).fetchone()
        return dict(row) if row else None

    def count_seen(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS c FROM seen_posts").fetchone()
        return int(row["c"]) if row else 0
