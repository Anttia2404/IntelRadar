"""PostgreSQL repository boundary for normalized source-origin news.

The DB-API connection is injected by the caller. This module imports no driver,
opens no connection, applies no migrations, and never reads runtime SQLite.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Protocol

from .models import NewsItem
from .sources.url import canonicalize_url


class Cursor(Protocol):
    def execute(self, operation: str, parameters: tuple[Any, ...] = ...) -> Any: ...
    def executemany(self, operation: str, seq_of_parameters: Iterable[tuple[Any, ...]]) -> Any: ...
    def fetchall(self) -> list[tuple[Any, ...]]: ...
    def close(self) -> None: ...


class Connection(Protocol):
    def cursor(self) -> Cursor: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class PostgresNewsRepository:
    """Persist a source batch atomically and project saved rows as NewsItems."""

    def __init__(self, connection: Connection) -> None:
        if not all(callable(getattr(connection, method, None)) for method in ("cursor", "commit", "rollback")):
            raise TypeError("connection must provide cursor, commit, and rollback")
        self._connection = connection

    def save_source_batch(self, source_id: str, items: Iterable[NewsItem]) -> int:
        """Insert one configured source batch; existing canonical rows win."""
        if bool(getattr(self._connection, "autocommit", False)):
            raise ValueError("PostgreSQL writes require autocommit=False")
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_id must be non-empty")
        rows: list[tuple[Any, ...]] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, NewsItem):
                raise TypeError("repository inputs must be NewsItem instances")
            if item.source_id != source_id:
                raise ValueError("all items must belong to the requested source")
            key = canonicalize_url(item.original_url)
            if key in seen:
                continue
            seen.add(key)
            rows.append((source_id, key, item.original_url, item.title,
                         item.published_at, item.collected_at, item.source_summary))
        if not rows:
            return 0

        cursor = self._connection.cursor()
        try:
            cursor.executemany(
                "INSERT INTO news_items "
                "(source_id, canonical_url, original_url, title, published_at, collected_at, source_summary) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (canonical_url) DO NOTHING",
                rows,
            )
            inserted = max(0, int(getattr(cursor, "rowcount", 0)))
            self._connection.commit()
            return inserted
        except Exception:
            self._connection.rollback()
            raise
        finally:
            cursor.close()

    def list_items(self, *, limit: int = 500) -> tuple[NewsItem, ...]:
        """Read source-linked items in stable newest-first order."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5000:
            raise ValueError("limit must be between 1 and 5000")
        cursor = self._connection.cursor()
        try:
            cursor.execute(
                "SELECT n.title, n.original_url, n.source_id, s.name, n.collected_at, "
                "n.published_at, n.source_summary "
                "FROM news_items AS n JOIN sources AS s ON s.id = n.source_id "
                "ORDER BY COALESCE(n.published_at, n.collected_at) DESC, n.canonical_url ASC "
                "LIMIT %s",
                (limit,),
            )
            result = []
            for title, original_url, source_id, source_name, collected, published, summary in cursor.fetchall():
                result.append(NewsItem(
                    title=title,
                    original_url=original_url,
                    source_id=source_id,
                    source_name=source_name,
                    collected_at=_aware_datetime(collected, "collected_at"),
                    published_at=_aware_datetime(published, "published_at") if published is not None else None,
                    source_summary=summary,
                ))
            return tuple(result)
        finally:
            cursor.close()


def _aware_datetime(value: Any, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"database returned invalid timezone-aware {field}")
    return value
