"""Manual, per-source public-source update orchestration."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable

from ..store import SQLiteNewsStore, open_project_store
from .public_fetch import (
    DEFAULT_TIMEOUT_SECONDS,
    PUBLIC_SOURCES,
    HTTPTransport,
    PublicSourceFetchError,
    fetch_public_source,
)


@dataclass(frozen=True, slots=True)
class SourceUpdate:
    source_id: str
    state: str
    fetched_count: int
    saved_count: int
    message: str


def update_public_sources(
    source_ids: Iterable[str],
    *,
    collected_at: datetime,
    transport: HTTPTransport | None = None,
    include_prereleases: bool = False,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    store_factory: Callable[[], SQLiteNewsStore] = open_project_store,
) -> tuple[SourceUpdate, ...]:
    """Fetch each selected source once; save each non-empty source atomically.

    All identifiers and shared options are validated before any request or store
    access. A failed source does not prevent later sources from being attempted.
    Empty responses never open the store.
    """

    if isinstance(source_ids, str):
        selected = (source_ids,)
    else:
        selected = tuple(source_ids)
    if not selected:
        raise ValueError("at least one allowlisted source ID is required")
    if len(set(selected)) != len(selected):
        raise ValueError("source IDs must not contain duplicates")
    if any(source_id not in PUBLIC_SOURCES for source_id in selected):
        raise ValueError("source IDs must come from the fixed allowlist")
    if not isinstance(collected_at, datetime) or collected_at.tzinfo is None or collected_at.utcoffset() is None:
        raise ValueError("collected_at must be timezone-aware")
    if type(include_prereleases) is not bool:
        raise ValueError("include_prereleases must be a bool")

    results: list[SourceUpdate] = []
    for source_id in selected:
        try:
            items = fetch_public_source(
                source_id,
                collected_at=collected_at,
                transport=transport,
                include_prereleases=include_prereleases,
                timeout=timeout,
            )
        except PublicSourceFetchError as error:
            results.append(SourceUpdate(source_id, "failed", 0, 0, str(error)))
            continue
        except (ValueError, TypeError) as error:
            results.append(SourceUpdate(source_id, "failed", 0, 0, str(error)))
            continue

        if not items:
            results.append(SourceUpdate(source_id, "empty", 0, 0, "no records; store unchanged"))
            continue

        try:
            store = store_factory()
            try:
                saved_count = store.save_items(items)
            finally:
                store.close()
        except (sqlite3.Error, OSError, ValueError, TypeError) as error:
            # Do not print local database paths or driver details in the report.
            results.append(
                SourceUpdate(source_id, "failed", len(items), 0, f"local save failed ({type(error).__name__})")
            )
            continue
        results.append(
            SourceUpdate(source_id, "success", len(items), saved_count, "updated")
        )
    return tuple(results)
