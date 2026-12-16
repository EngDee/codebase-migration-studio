"""Extract structured candidate facts from document bytes.

Text-layer only (text/plain and embedded PDF text when present).
Does not invent registration numbers, financial figures, or partnerships.
OCR for scanned images is a separate capability and remains partial until
an OCR provider is configured and validated.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

EXTRACTOR_VERSION = "text-v1"

# Conservative patterns — only surface when explicit labels appear in source text.
_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    (
        "registration_number",
        re.compile(
            r"(?i)(?:registration|reg\.?|certificate)\s*(?:no\.?|number|#)?\s*[:#]?\s*([A-Z0-9][A-Z0-9\\-/]{3,30})",
        ),
        0.75,
    ),
    (
        "company_name",
        re.compile(
            r"(?i)(?:company|organisation|organization|business)\s*name\s*[:#]?\s*([^\n]{3,120})",
        ),
        0.65,
    ),
    (
        "country",
        re.compile(r"(?i)(?:country|jurisdiction|registered\s+in)\s*[:#]?\s*([A-Za-z ]{2,60})"),
        0.6,
    ),
    (
        "financial_figure",
        re.compile(
            r"(?i)(?:revenue|turnover|budget|grant\s+amount|total\s+cost)\s*[:#]?\s*"
            r"((?:USD|KES|EUR|GBP|\$|£|€)?\s*[0-9][0-9,]*(?:\.\d{1,2})?(?:\s*(?:million|m|k))?)",
        ),
        0.7,
    ),
    (
        "partnership",
        re.compile(
            r"(?i)(?:partner(?:ship)?|in\s+collaboration\s+with|mou\s+with)\s*[:#]?\s*([^\n]{3,120})",
        ),
        0.55,
    ),
    (
        "year_founded",
        re.compile(r"(?i)(?:founded|established|incorporated)\s*(?:in\s*)?(19|20)\d{2}"),
        0.7,
    ),
]


@dataclass
class ExtractedFact:
    fact_key: str
    fact_value: str
    page_ref: str | None
    excerpt: str
    confidence: float


def _decode_text(data: bytes, content_type: str | None) -> str | None:
    ct = (content_type or "").lower()
    if ct.startswith("text/") or ct in ("", "application/json"):
        for enc in ("utf-8", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return None
    if "pdf" in ct:
        # Best-effort: extract readable ASCII/UTF-8 fragments from PDF streams.
        # Not a full PDF parser; scanned PDFs without text layer yield nothing.
        try:
            raw = data.decode("latin-1", errors="ignore")
        except Exception:
            return None
        # Pull text-ish runs between parentheses (common in content streams)
        chunks = re.findall(r"\(([^)]{4,200})\)", raw)
        if not chunks:
            # Fallback: contiguous printable runs
            runs = re.findall(r"[\x20-\x7e]{20,}", raw)
            text = "\n".join(runs[:200])
        else:
            text = "\n".join(chunks[:400])
        return text if len(text.strip()) >= 20 else None
    # Images / office docs: no silent OCR invention
    return None


def _page_ref_for_offset(text: str, start: int) -> str:
    # Approximate page by form-feed or ~3000-char pages
    prefix = text[:start]
    if "\f" in prefix:
        return f"page:{prefix.count(chr(12)) + 1}"
    return f"offset:{start // 3000 + 1}"


def extract_facts_from_bytes(
    data: bytes,
    *,
    content_type: str | None = None,
    filename: str | None = None,
) -> list[ExtractedFact]:
    """Return candidate facts grounded in source text only."""
    text = _decode_text(data, content_type)
    if not text or len(text.strip()) < 8:
        return []

    found: list[ExtractedFact] = []
    seen: set[tuple[str, str]] = set()

    for key, pattern, conf in _PATTERNS:
        for m in pattern.finditer(text):
            value = (m.group(1) if m.lastindex else m.group(0)).strip()
            value = re.sub(r"\s+", " ", value).strip(" .;,")
            if len(value) < 2:
                continue
            # Never treat placeholder-looking values as facts
            if re.search(r"(?i)^(n/?a|none|tbd|todo|xxx+)$", value):
                continue
            dedupe = (key, value.lower())
            if dedupe in seen:
                continue
            seen.add(dedupe)
            start = m.start()
            excerpt = text[max(0, start - 40) : start + len(m.group(0)) + 40].strip()
            found.append(
                ExtractedFact(
                    fact_key=key,
                    fact_value=value[:500],
                    page_ref=_page_ref_for_offset(text, start),
                    excerpt=excerpt[:400],
                    confidence=conf,
                )
            )
            if len(found) >= 40:
                return found

    # Filename category hint is metadata only — not a business fact.
    _ = filename
    return found
