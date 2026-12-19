"""Allowlisted discovery sources — DB funding_sources is authority when provided."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_ALLOWLIST_PATH = Path(__file__).resolve().parent / "allowlist.json"


def load_allowlist(path: Path | None = None) -> list[dict]:
    """Static fallback used when no DB session is available (tests / offline)."""
    p = path or DEFAULT_ALLOWLIST_PATH
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return list(data.get("sources", []))


def sources_from_funding_rows(rows: list) -> list[dict]:
    """Map FundingSource ORM rows (or duck-typed objects) to allowlist entries."""
    out: list[dict] = []
    for row in rows:
        enabled = getattr(row, "enabled", True)
        if not enabled:
            continue
        out.append(
            {
                "id": getattr(row, "slug", None) or getattr(row, "id", ""),
                "name": getattr(row, "name", ""),
                "host": (getattr(row, "host", "") or "").lower(),
                "path_prefix": getattr(row, "path_prefix", None) or "/",
                "enabled": True,
                "region": getattr(row, "geographic_coverage", None),
            }
        )
    # Always keep fixture hosts for CI
    for src in load_allowlist():
        host = (src.get("host") or "").lower()
        if host in ("example.org", "fixtures.grantpilot.local") and src not in out:
            out.append(src)
    return out


def is_url_allowed(url: str, sources: list[dict] | None = None) -> bool:
    sources = sources if sources is not None else load_allowlist()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"
    for src in sources:
        if not src.get("enabled", True):
            continue
        allowed_host = (src.get("host") or "").lower()
        if host != allowed_host:
            continue
        prefix = src.get("path_prefix") or "/"
        if path.startswith(prefix):
            return True
    return False
