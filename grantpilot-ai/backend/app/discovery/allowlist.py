"""Allowlisted discovery sources — only these hosts/paths may be fetched."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_ALLOWLIST_PATH = Path(__file__).resolve().parent / "allowlist.json"


def load_allowlist(path: Path | None = None) -> list[dict]:
    p = path or DEFAULT_ALLOWLIST_PATH
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return list(data.get("sources", []))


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
