"""Opt-in local SQLite storage for normalized source-origin news records."""

from __future__ import annotations

import os
import sqlite3
import stat
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .cli import PROJECT_ROOT, _is_reparse_point
from .models import NewsItem
from .sources.url import canonicalize_url

_APPLICATION_ID = "intel-radar-local-store-v1"
_RELATIVE_DATABASE = Path("services") / "api" / "runtime" / "intel-radar.sqlite3"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS store_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS news_items (
    canonical_url TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    original_url TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    published_at TEXT,
    collected_at TEXT NOT NULL,
    source_summary TEXT
);
"""


def _is_safe_regular_file(file_stat: os.stat_result) -> bool:
    """Reject reparse points and multiply-linked files before SQLite opens them."""
    return (
        not _is_reparse_point(file_stat)
        and stat.S_ISREG(file_stat.st_mode)
        and file_stat.st_nlink == 1
    )


class SQLiteNewsStore:
    """A store around an explicit SQLite connection; no network or raw payloads."""

    def __init__(self, connection: sqlite3.Connection, *, read_only: bool = False) -> None:
        if not isinstance(connection, sqlite3.Connection):
            raise TypeError("connection must be a sqlite3.Connection")
        self._connection = connection
        self._read_only = read_only
        if read_only:
            self._connection.execute("PRAGMA query_only = ON")
            marker = self._connection.execute(
                "SELECT value FROM store_meta WHERE key = ?", ("application",)
            ).fetchone()
            if marker != (_APPLICATION_ID,):
                raise ValueError("database is not an Intel Radar store")
            self._connection.execute("SELECT 1 FROM news_items LIMIT 0")
            return
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript(_SCHEMA)
        self._connection.execute(
            "INSERT INTO store_meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO NOTHING",
            ("application", _APPLICATION_ID),
        )
        self._connection.commit()

    @classmethod
    def in_memory(cls) -> SQLiteNewsStore:
        """Create an isolated in-memory store, intended for tests and previews."""

        return cls(sqlite3.connect(":memory:"))

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> SQLiteNewsStore:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def save_items(self, items: Iterable[NewsItem]) -> int:
        """Persist valid records atomically; existing canonical entries win."""

        rows: list[tuple[str, str, str, str, str, str | None, str, str | None]] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, NewsItem):
                raise TypeError("store inputs must be NewsItem instances")
            canonical_url = canonicalize_url(item.original_url)
            if canonical_url in seen:
                continue
            seen.add(canonical_url)
            rows.append(
                (
                    canonical_url,
                    item.title,
                    item.original_url,
                    item.source_id,
                    item.source_name,
                    item.published_at.isoformat() if item.published_at else None,
                    item.collected_at.isoformat(),
                    item.source_summary,
                )
            )

        try:
            self._connection.execute("BEGIN IMMEDIATE")
            cursor = self._connection.executemany(
                "INSERT INTO news_items(canonical_url, title, original_url, source_id, "
                "source_name, published_at, collected_at, source_summary) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(canonical_url) DO NOTHING",
                rows,
            )
            self._connection.commit()
            return cursor.rowcount
        except sqlite3.Error:
            self._connection.rollback()
            raise

    def list_items(self) -> tuple[NewsItem, ...]:
        """Read source-origin records without loading any raw upload data."""

        rows = self._connection.execute(
            "SELECT title, original_url, source_id, source_name, collected_at, "
            "published_at, source_summary FROM news_items "
            "ORDER BY collected_at DESC, canonical_url ASC"
        ).fetchall()
        return tuple(
            NewsItem(
                title=row[0],
                original_url=row[1],
                source_id=row[2],
                source_name=row[3],
                collected_at=datetime.fromisoformat(row[4]),
                published_at=datetime.fromisoformat(row[5]) if row[5] else None,
                source_summary=row[6],
            )
            for row in rows
        )

    def count(self) -> int:
        return int(self._connection.execute("SELECT COUNT(*) FROM news_items").fetchone()[0])


def _project_database_path(*, create: bool) -> tuple[Path, bool] | None:
    root = Path(os.path.abspath(os.fspath(PROJECT_ROOT)))
    try:
        root_stat = os.lstat(root)
    except OSError as error:
        raise ValueError("project root is unavailable") from error
    if _is_reparse_point(root_stat) or not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("project root must be a real directory")

    current = root
    parent_parts = _RELATIVE_DATABASE.parent.parts
    for index, part in enumerate(parent_parts):
        current = current / part
        try:
            part_stat = os.lstat(current)
        except FileNotFoundError:
            if not create:
                return None
            try:
                os.mkdir(current)
            except FileExistsError:
                pass
            except OSError as error:
                raise ValueError("reserved database directory cannot be created") from error
            try:
                part_stat = os.lstat(current)
            except OSError as error:
                raise ValueError("reserved database directory is unavailable") from error
        except OSError as error:
            raise ValueError("reserved database directory is unavailable") from error
        if _is_reparse_point(part_stat) or not stat.S_ISDIR(part_stat.st_mode):
            raise ValueError("database path may not traverse a symlink or reparse point")
        if index == len(parent_parts) - 1:
            allowed_names = {
                "intel-radar.sqlite3",
                "intel-radar.sqlite3-journal",
                "intel-radar.sqlite3-wal",
                "intel-radar.sqlite3-shm",
            }
            try:
                for entry in current.iterdir():
                    entry_stat = os.lstat(entry)
                    if entry.name not in allowed_names:
                        raise ValueError("reserved database directory contains an unknown file")
                    if not _is_safe_regular_file(entry_stat):
                        raise ValueError("reserved database directory contains an unsafe file")
            except OSError as error:
                raise ValueError("reserved database directory cannot be inspected") from error

    target = root / _RELATIVE_DATABASE
    created = False
    try:
        os.lstat(target)
    except FileNotFoundError:
        if not create:
            return None
        sidecars = tuple(target.with_name(target.name + suffix) for suffix in ("-journal", "-wal", "-shm"))
        if any(os.path.lexists(sidecar) for sidecar in sidecars):
            raise ValueError("orphaned database sidecar blocks creation")
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(target, flags, 0o600)
            os.close(descriptor)
            created = True
        except FileExistsError as error:
            raise ValueError("reserved database file appeared during creation") from error
        except OSError as error:
            raise ValueError("reserved database file cannot be created") from error
    except OSError as error:
        raise ValueError("reserved database file cannot be inspected") from error

    try:
        file_stat = os.lstat(target)
    except OSError as error:
        raise ValueError("reserved database file is unavailable") from error
    if not _is_safe_regular_file(file_stat):
        raise ValueError("database file must be an unlinked regular file")
    return target, created


def open_existing_project_store() -> SQLiteNewsStore | None:
    """Open the reserved project database read-only without creating anything."""

    located = _project_database_path(create=False)
    if located is None:
        return None
    target, _ = located
    try:
        connection = sqlite3.connect(
            target.as_uri() + "?mode=ro", uri=True, timeout=5.0
        )
        return SQLiteNewsStore(connection, read_only=True)
    except (sqlite3.Error, ValueError) as error:
        try:
            connection.close()
        except (NameError, sqlite3.Error):
            pass
        raise ValueError("reserved database is invalid or unavailable") from error


def open_project_store() -> SQLiteNewsStore:
    """Open only the repository's reserved database, creating it no-clobber.

    Existing databases are accepted only if their metadata identifies this
    store. The function never accepts a path from a request or caller.
    """

    located = _project_database_path(create=True)
    if located is None:
        raise ValueError("reserved database path is unavailable")
    target, created = located
    try:
        if not created:
            check = sqlite3.connect(target.as_uri() + "?mode=ro", uri=True, timeout=5.0)
            try:
                marker = check.execute(
                    "SELECT value FROM store_meta WHERE key = ?", ("application",)
                ).fetchone()
                check.execute("SELECT 1 FROM news_items LIMIT 0")
            finally:
                check.close()
            if marker != (_APPLICATION_ID,):
                raise ValueError("reserved database is not an Intel Radar store")
        connection = sqlite3.connect(target.as_uri() + "?mode=rw", uri=True, timeout=5.0)
        return SQLiteNewsStore(connection)
    except ValueError:
        raise
    except sqlite3.Error as error:
        raise ValueError("reserved database is invalid or unavailable") from error


_DAILY_STORE_ROOT = ".local-intel-radar"
_DAILY_STORE_DEFAULT = Path(_DAILY_STORE_ROOT) / "intel-radar-daily.sqlite3"


def _daily_database_target(relative_path: str | Path, *, create: bool) -> tuple[Path, bool] | None:
    """Resolve a dedicated local store under the project without following reparse points."""
    raw = os.fspath(relative_path)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise ValueError("daily database path must be a workspace-relative path")
    if any(part == ".." for part in raw.replace("\\", "/").split("/")):
        raise ValueError("daily database path may not traverse its workspace")
    relative = Path(raw)
    if relative.is_absolute() or not relative.parts or relative.parts[0] != _DAILY_STORE_ROOT:
        raise ValueError("daily database path must be under .local-intel-radar")
    if relative.suffix.lower() != ".sqlite3":
        raise ValueError("daily database file must use the .sqlite3 suffix")

    root = Path(os.path.abspath(os.fspath(PROJECT_ROOT)))
    try:
        root_stat = os.lstat(root)
    except OSError as error:
        raise ValueError("project root is unavailable") from error
    if _is_reparse_point(root_stat) or not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("project root must be a real directory")

    current = root
    for part in relative.parts[:-1]:
        current = current / part
        try:
            part_stat = os.lstat(current)
        except FileNotFoundError:
            if not create:
                return None
            try:
                os.mkdir(current)
            except FileExistsError:
                pass
            except OSError as error:
                raise ValueError("daily database directory cannot be created") from error
            try:
                part_stat = os.lstat(current)
            except OSError as error:
                raise ValueError("daily database directory is unavailable") from error
        except OSError as error:
            raise ValueError("daily database directory cannot be inspected") from error
        if _is_reparse_point(part_stat) or not stat.S_ISDIR(part_stat.st_mode):
            raise ValueError("daily database path may not traverse a symlink or reparse point")

    target = root.joinpath(*relative.parts)
    created = False
    try:
        os.lstat(target)
    except FileNotFoundError:
        if not create:
            return None
        sidecars = tuple(target.with_name(target.name + suffix) for suffix in ("-journal", "-wal", "-shm"))
        if any(os.path.lexists(sidecar) for sidecar in sidecars):
            raise ValueError("orphaned daily database sidecar blocks creation")
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(target, flags, 0o600)
            os.close(descriptor)
            created = True
        except FileExistsError as error:
            raise ValueError("daily database appeared during creation") from error
        except OSError as error:
            raise ValueError("daily database cannot be created") from error
    except OSError as error:
        raise ValueError("daily database cannot be inspected") from error

    try:
        file_stat = os.lstat(target)
        if not _is_safe_regular_file(file_stat):
            raise ValueError("daily database must be an unlinked regular file")
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = target.with_name(target.name + suffix)
            if os.path.lexists(sidecar) and not _is_safe_regular_file(os.lstat(sidecar)):
                raise ValueError("daily database sidecar is unsafe")
    except OSError as error:
        raise ValueError("daily database is unavailable") from error
    return target, created


def open_existing_daily_store(relative_path: str | Path = _DAILY_STORE_DEFAULT) -> SQLiteNewsStore | None:
    """Read the dedicated daily store without creating it or touching legacy SQLite."""
    located = _daily_database_target(relative_path, create=False)
    if located is None:
        return None
    target, _ = located
    try:
        connection = sqlite3.connect(target.as_uri() + "?mode=ro", uri=True, timeout=5.0)
        return SQLiteNewsStore(connection, read_only=True)
    except (sqlite3.Error, ValueError) as error:
        try:
            connection.close()
        except (NameError, sqlite3.Error):
            pass
        raise ValueError("daily database is invalid or unavailable") from error


def open_daily_store(relative_path: str | Path = _DAILY_STORE_DEFAULT) -> SQLiteNewsStore:
    """Open/create only the separately named daily-use store, never the legacy database."""
    located = _daily_database_target(relative_path, create=True)
    if located is None:
        raise ValueError("daily database path is unavailable")
    target, created = located
    try:
        if not created:
            check = sqlite3.connect(target.as_uri() + "?mode=ro", uri=True, timeout=5.0)
            try:
                marker = check.execute(
                    "SELECT value FROM store_meta WHERE key = ?", ("application",)
                ).fetchone()
                check.execute("SELECT 1 FROM news_items LIMIT 0")
            finally:
                check.close()
            if marker != (_APPLICATION_ID,):
                raise ValueError("daily database is not an Intel Radar store")
        connection = sqlite3.connect(target.as_uri() + "?mode=rw", uri=True, timeout=5.0)
        return SQLiteNewsStore(connection)
    except ValueError:
        raise
    except sqlite3.Error as error:
        raise ValueError("daily database is invalid or unavailable") from error
