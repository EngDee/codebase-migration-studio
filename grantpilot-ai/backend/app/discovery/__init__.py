"""Grant discovery — allowlisted sources only; never invent opportunities."""
from app.discovery.allowlist import is_url_allowed, load_allowlist
from app.discovery.hunter import run_grant_hunter
from app.discovery.parser import parse_opportunity_document

__all__ = [
    "run_grant_hunter",
    "parse_opportunity_document",
    "load_allowlist",
    "is_url_allowed",
]
