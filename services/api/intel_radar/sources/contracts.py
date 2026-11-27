"""Offline source adapter contract.

Implementations parse payloads supplied by their caller. Fetching, scheduling,
persistence, and network access belong to separate pipeline components.
"""

from collections.abc import Iterable
from datetime import datetime
from typing import Protocol, runtime_checkable

from ..models import NewsItem


@runtime_checkable
class SourceAdapter(Protocol):
    """Structural contract for a source-specific, side-effect-free parser."""

    @property
    def source_id(self) -> str:
        """Stable identifier for the source implemented by this adapter."""

    def parse(
        self,
        payload: object,
        *,
        collected_at: datetime,
    ) -> Iterable[NewsItem]:
        """Parse supplied data; do not fetch it or invent missing source fields."""
