"""Conservative extraction from public HTML — no invented amounts/deadlines."""
from __future__ import annotations

import re
from html import unescape
from urllib.parse import urljoin, urlparse

from app.discovery.schemas import ExtractedOpportunity

FUNDING_HINT = re.compile(
    r"\b(grant|funding|fund|call for|programme|program|tender|opportunity|award|fellowship)\b",
    re.I,
)
HREF_RE = re.search  # alias unused
LINK_RE = re.compile(
    r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
    re.I | re.S,
)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.I | re.S)


def _strip_tags(s: str) -> str:
    return unescape(re.sub(r"<[^>]+>", " ", s)).strip()
    # collapse whitespace
    return re.sub(r"\s+", " ", _strip_tags.__wrapped__(s) if False else unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def clean_text(s: str) -> str:
    t = unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", t).strip()


def extract_candidates_from_html(html: str, page_url: str, *, max_items: int = 25) -> list[ExtractedOpportunity]:
    """Extract candidate opportunities from links/titles only when funding-related.

    Does not invent eligibility, amounts, or deadlines.
    """
    out: list[ExtractedOpportunity] = []
    seen: set[str] = set()

    # Prefer structured data- attributes when present (fixture / well-formed pages)
    from app.discovery.parser import parse_simple_html

    structured = parse_simple_html(html, page_url)
    for item in structured:
        if not item.insufficient_source and item.title and item.title != "insufficient-source":
            key = f"{item.source_url}|{item.title.lower()}"
            if key not in seen:
                seen.add(key)
                out.append(item)

    page_host = (urlparse(page_url).hostname or "").lower()

    for m in LINK_RE.finditer(html):
        href, inner = m.group(1), m.group(2)
        text = clean_text(inner)
        if len(text) < 12 or len(text) > 280:
            continue
        if not FUNDING_HINT.search(text):
            continue
        abs_url = urljoin(page_url, href)
        host = (urlparse(abs_url).hostname or "").lower()
        # Stay on same host family to avoid following off-network ads
        if host and page_host and not (host == page_host or host.endswith("." + page_host) or page_host.endswith("." + host)):
            # allow subdomain of same registrable — simplified: require same host or parent
            if page_host not in host and host not in page_host:
                continue
        key = f"{abs_url}|{text.lower()}"
        if key in seen:
            continue
        seen.add(key)
        out.append(
            ExtractedOpportunity(
                title=text[:500],
                funder=None,
                source_url=abs_url[:1000],
                opportunity_type="grant",
                deadline=None,
                summary=None,
                evidence_quotes=[text[:300]],
            )
        )
        if len(out) >= max_items:
            break

    if not out:
        title_m = H1_RE.search(html) or TITLE_RE.search(html)
        if title_m:
            title = clean_text(title_m.group(1))
            if title and FUNDING_HINT.search(title):
                out.append(
                    ExtractedOpportunity(
                        title=title[:500],
                        source_url=page_url,
                        opportunity_type="grant",
                        evidence_quotes=[title[:300]],
                    )
                )

    if not out:
        out.append(
            ExtractedOpportunity(
                title="insufficient-source",
                source_url=page_url,
                opportunity_type="other",
                insufficient_source=True,
                insufficiency_reason="No funding-related structured fields or links found",
                evidence_quotes=[],
            )
        )
    return out
