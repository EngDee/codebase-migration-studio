"""Deterministic parsers for fixture JSON / simple HTML — no LLM required in CI."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html import unescape
from typing import Any

from app.discovery.schemas import ExtractedOpportunity, InstrumentType, RecordType

VALID_TYPES = {"grant", "loan", "equity", "prize", "other"}
VALID_RECORD_TYPES = {
    "open_call",
    "project_portfolio",
    "procurement_notice",
    "funding_programme",
    "other",
}


def _norm_type(value: str | None) -> InstrumentType:
    v = (value or "grant").strip().lower()
    if v not in VALID_TYPES:
        return "other"
    return v  # type: ignore[return-value]


def _norm_record_type(value: str | None) -> RecordType:
    v = (value or "other").strip().lower()
    if v not in VALID_RECORD_TYPES:
        return "other"
    return v  # type: ignore[return-value]


def _parse_deadline(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(text.replace("Z", "+0000"), fmt.replace("%z", "%z") if "%z" in fmt else fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_json_document(raw: str, source_url: str) -> list[ExtractedOpportunity]:
    data = json.loads(raw)
    items = data if isinstance(data, list) else data.get("opportunities", [])
    out: list[ExtractedOpportunity] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = (item.get("title") or "").strip()
        if not title:
            continue
        url = (item.get("source_url") or source_url).strip()
        quotes = item.get("evidence_quotes") or []
        if isinstance(quotes, str):
            quotes = [quotes]
        out.append(
            ExtractedOpportunity(
                title=title[:500],
                funder=(item.get("funder") or None),
                source_url=url,
                opportunity_type=_norm_type(item.get("opportunity_type") or item.get("type")),
                record_type=_norm_record_type(item.get("record_type")),
                deadline=_parse_deadline(item.get("deadline")),
                summary=(item.get("summary") or None),
                evidence_quotes=[str(q)[:300] for q in quotes][:8],
                insufficient_source=bool(item.get("insufficient_source", False)),
                insufficiency_reason=item.get("insufficiency_reason"),
            )
        )
    return out


def parse_simple_html(raw: str, source_url: str) -> list[ExtractedOpportunity]:
    """Extract from minimal semantic HTML used in fixtures (not a general scraper)."""
    title_m = re.search(r"<h1[^>]*>(.*?)</h1>", raw, re.I | re.S)
    funder_m = re.search(r'data-funder="([^"]+)"', raw, re.I)
    type_m = re.search(r'data-type="([^"]+)"', raw, re.I)
    record_m = re.search(r'data-record-type="([^"]+)"', raw, re.I)
    deadline_m = re.search(r'data-deadline="([^"]+)"', raw, re.I)
    summary_m = re.search(r"<p class=\"summary\"[^>]*>(.*?)</p>", raw, re.I | re.S)

    if not title_m:
        return [
            ExtractedOpportunity(
                title="insufficient-source",
                source_url=source_url,
                opportunity_type="other",
                insufficient_source=True,
                insufficiency_reason="No h1 title found in HTML fixture",
                evidence_quotes=[],
            )
        ]

    title = unescape(re.sub(r"<[^>]+>", "", title_m.group(1))).strip()
    summary = None
    if summary_m:
        summary = unescape(re.sub(r"<[^>]+>", "", summary_m.group(1))).strip()

    quotes = [title]
    if summary:
        quotes.append(summary[:300])

    return [
        ExtractedOpportunity(
            title=title[:500],
            funder=unescape(funder_m.group(1)).strip() if funder_m else None,
            source_url=source_url,
            opportunity_type=_norm_type(type_m.group(1) if type_m else "grant"),
            record_type=_norm_record_type(record_m.group(1) if record_m else None),
            deadline=_parse_deadline(deadline_m.group(1) if deadline_m else None),
            summary=summary,
            evidence_quotes=quotes,
        )
    ]


def parse_opportunity_document(raw: str, source_url: str, content_type: str = "application/json") -> list[ExtractedOpportunity]:
    ct = (content_type or "").lower()
    stripped = raw.lstrip()
    if "html" in ct or stripped[:1] == "<":
        return parse_simple_html(raw, source_url)
    return parse_json_document(raw, source_url)
