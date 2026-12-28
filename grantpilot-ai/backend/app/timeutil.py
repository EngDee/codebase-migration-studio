"""UTC datetime helpers — consistent serialization across SQLite and PostgreSQL."""
from __future__ import annotations

from datetime import datetime, timezone


def as_utc(dt: datetime | None) -> datetime | None:
    """Coerce naive datetimes to UTC-aware; convert aware to UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_isoformat(dt: datetime | None) -> str | None:
    """Canonical UTC ISO-8601 with Z suffix (never naive, never +00:00)."""
    u = as_utc(dt)
    if u is None:
        return None
    return u.isoformat().replace("+00:00", "Z")
