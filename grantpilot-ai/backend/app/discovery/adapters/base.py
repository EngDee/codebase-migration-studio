"""Adapter interface for region-specific source handling."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.discovery.schemas import ExtractedOpportunity


@dataclass
class AdapterSource:
    slug: str
    name: str
    official_url: str
    host: str
    path_prefix: str = "/"
    region: str = "global"
    country_codes: str | None = None
    categories: str | None = None
    access_method: str = "https_get"


@dataclass
class ScanOutcome:
    source_slug: str
    url: str
    success: bool
    opportunities: list[ExtractedOpportunity] = field(default_factory=list)
    error: str | None = None
    http_status: int | None = None
    bytes_fetched: int = 0


class SourceAdapter(Protocol):
    region: str
    sources: list[AdapterSource]

    async def scan_source(self, source: AdapterSource, *, live: bool) -> ScanOutcome:
        ...
