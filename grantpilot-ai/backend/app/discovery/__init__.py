"""Grant discovery — allowlisted sources only; never invent opportunities."""
from app.discovery.hunter import run_grant_hunter, parse_opportunity_document
from app.discovery.allowlist import load_allowlist, is_url_allowed

__all__ = [
    "run_grant_hunter",
    "parse_opportunity_document",
    "load_allowlist",
    "is_url_allowed",
]
