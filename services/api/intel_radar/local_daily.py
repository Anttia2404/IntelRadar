"""Loopback-only daily app with explicit, same-origin refresh into its own SQLite store."""

from __future__ import annotations

import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request

from .api import create_app
from .sources.public_fetch import PUBLIC_SOURCES, HTTPTransport, UrllibHTTPTransport
from .sources.public_update import SourceUpdate, update_public_sources
from .store import _DAILY_STORE_DEFAULT, open_daily_store, open_existing_daily_store


class _StatusTransport:
    """Capture only HTTP status for the fixed allowlist, without reading bodies itself."""

    def __init__(self, inner: HTTPTransport) -> None:
        self._inner = inner
        self.status_by_source: dict[str, int | None] = {}

    def open(self, request, *, timeout: float):
        source_id = next(
            (key for key, source in PUBLIC_SOURCES.items() if request.full_url == source.url),
            None,
        )
        if source_id is None:
            raise ValueError("request is outside the fixed public-source allowlist")
        self.status_by_source[source_id] = None
        try:
            response = self._inner.open(request, timeout=timeout)
        except Exception as error:
            status = getattr(error, "status_code", None)
            self.status_by_source[source_id] = status if isinstance(status, int) else None
            raise
        status = getattr(response, "status", None)
        self.status_by_source[source_id] = status if isinstance(status, int) else None
        return response


def _format_source_result(result: SourceUpdate, source_name: str, status: int | None) -> dict[str, object]:
    message = result.message if result.state != "success" else "updated"
    return {
        "source_id": result.source_id,
        "source_name": source_name,
        "http_status": status,
        "state": result.state,
        "parsed": result.fetched_count,
        "inserted": result.saved_count,
        "message": message,
    }


def create_local_daily_app(
    *,
    database_path: str | Path = _DAILY_STORE_DEFAULT,
    allowed_web_origin: str = "http://127.0.0.1:3000",
    expected_host: str = "127.0.0.1:8000",
    transport_factory: Callable[[], HTTPTransport] | None = None,
    refresh_lock: threading.Lock | None = None,
) -> FastAPI:
    """Create the local daily app; reads are lazy, refresh is explicit and bounded."""

    selected_path = Path(database_path)

    def load_items():
        store = open_existing_daily_store(selected_path)
        if store is None:
            return ()
        with store:
            return store.list_items()

    app = create_app(items_provider=load_items)
    app.state.refresh_lock = refresh_lock or threading.Lock()

    @app.post("/api/v1/refresh", tags=["local-refresh"])
    def refresh(request: Request) -> dict[str, object]:
        if (
            request.url.scheme != "http"
            or request.headers.get("host") != expected_host
            or request.headers.get("origin") != allowed_web_origin
        ):
            raise HTTPException(status_code=403, detail="Same-origin loopback request required")
        length = request.headers.get("content-length")
        if request.headers.get("transfer-encoding") or length not in (None, "0"):
            raise HTTPException(status_code=400, detail="Refresh request must not include a body")
        lock = app.state.refresh_lock
        if not lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="A refresh is already running")
        collected_at = datetime.now().astimezone()
        try:
            transport = _StatusTransport((transport_factory or UrllibHTTPTransport)())
            updates = update_public_sources(
                tuple(PUBLIC_SOURCES),
                collected_at=collected_at,
                transport=transport,
                store_factory=lambda: open_daily_store(selected_path),
            )
        finally:
            lock.release()
        return {
            "collected_at": collected_at.isoformat(),
            "sources": [
                _format_source_result(result, PUBLIC_SOURCES[result.source_id].source_name,
                                      transport.status_by_source.get(result.source_id))
                for result in updates
            ],
        }

    return app


def daily_database_path_from_environment() -> Path:
    """Resolve an operator-selected relative path; it is never accepted from a request."""

    return Path(os.environ.get("INTEL_RADAR_DAILY_DB_PATH", os.fspath(_DAILY_STORE_DEFAULT)))
