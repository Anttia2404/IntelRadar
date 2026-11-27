"""Read-only FastAPI surface over saved source-origin records.

Importing this module and creating the app do not open the local database.
The SQLite store is opened read-only only when a saved-data route is requested.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Callable, Iterable, Literal

from fastapi import FastAPI, HTTPException, Query

from .api_projection import (
    normalize_watchlist_keywords,
    project_briefing,
    project_feed,
    project_watchlist,
)
from .cli import _parse_timezone
from .models import NewsItem
from .store import open_existing_project_store
from .scheduler import LOCAL_ZONE
from .postgres_store import PostgresNewsRepository


def load_saved_items() -> tuple[NewsItem, ...]:
    """Read current SQLite records without creating a missing store."""

    store = open_existing_project_store()
    if store is None:
        return ()
    with store:
        return store.list_items()


def load_postgres_saved_items(connection_factory: Callable[[], object]) -> tuple[NewsItem, ...]:
    """Read one PostgreSQL snapshot using an operator-injected connection factory."""

    connection = connection_factory()
    try:
        return PostgresNewsRepository(connection).list_items()
    finally:
        close = getattr(connection, "close", None)
        if not callable(close):
            raise TypeError("PostgreSQL connection must provide close()")
        close()


def create_app(
    *,
    items_provider: Callable[[], Iterable[NewsItem]] | None = None,
    backend: Literal["sqlite", "postgres"] = "sqlite",
    postgres_connection_factory: Callable[[], object] | None = None,
) -> FastAPI:
    """Build read-only routes without opening a store during construction.

    SQLite remains the default. PostgreSQL is opt-in and requires a caller-owned
    connection factory; a selected backend never falls back to the other store.
    """

    if backend not in {"sqlite", "postgres"}:
        raise ValueError("backend must be 'sqlite' or 'postgres'")
    if backend == "sqlite":
        if postgres_connection_factory is not None:
            raise ValueError("postgres_connection_factory requires backend='postgres'")
        provide_items = items_provider or load_saved_items
    else:
        if items_provider is not None:
            raise ValueError("items_provider cannot be combined with backend='postgres'")
        if not callable(postgres_connection_factory):
            raise ValueError("backend='postgres' requires postgres_connection_factory")
        provide_items = lambda: load_postgres_saved_items(postgres_connection_factory)
    app = FastAPI(title="Intel Radar API")

    def read_items() -> tuple[NewsItem, ...]:
        try:
            return tuple(provide_items())
        except Exception as error:
            raise HTTPException(status_code=503, detail="Saved store unavailable") from error

    def projection(callable_, *args, **kwargs):
        try:
            return callable_(*args, **kwargs)
        except (ValueError, TypeError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/feed", tags=["read"])
    def feed() -> dict[str, object]:
        return project_feed(read_items())

    @app.get("/api/v1/watchlist", tags=["read"])
    def watchlist(keyword: list[str] = Query(default=[])) -> dict[str, object]:
        normalized = projection(normalize_watchlist_keywords, keyword)
        if not normalized:
            raise HTTPException(status_code=422, detail="at least one keyword is required")
        return projection(project_watchlist, read_items(), normalized)

    @app.get("/api/v1/briefing", tags=["read"])
    def briefing(
        day: date | None = None,
        timezone_name: str = Query(default="+07:00", alias="timezone"),
    ) -> dict[str, object]:
        selected_day = day or datetime.now(LOCAL_ZONE).date()
        try:
            zone = _parse_timezone(timezone_name)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return projection(project_briefing, read_items(), day=selected_day, timezone=zone)

    return app
