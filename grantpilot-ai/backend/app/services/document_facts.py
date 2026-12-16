"""Extract structured candidate facts from document bytes.

Text-layer only via plain text, pypdf (PDF), and python-docx (DOCX).
Does not invent registration numbers, financial figures, or partnerships.
OCR for scanned images remains behind GRANTPILOT_OCR_ENABLED (not implemented here).
"""
from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass

EXTRACTOR_VERSION = "text-v2"

# Hyphen last in class so it is literal; allow letters, digits, slash, period, hyphen.
_REG_VALUE = r"([A-Za-z0-9][A-Za-z0-9./-]{2,40})"

_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    (
        "registration_number",
        re.compile(
            rf"(?i)(?:registration|reg\.?|certificate)\s*(?:no\.?|number|#)?\s*[:#]?\s*{_REG_VALUE}",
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
    page_ref_approximate: bool = True


def _ocr_enabled() -> bool:
    return (os.getenv("GRANTPILOT_OCR_ENABLED") or "").lower() in ("1", "true", "yes")


def _decode_plain(data: bytes) -> str | None:
    for enc in ("utf-8", "latin-1"):
        try:
            text = data.decode(enc)
            return text if text.strip() else None
        except UnicodeDecodeError:
            continue
    return None


def _decode_pdf(data: bytes) -> tuple[str | None, list[tuple[int, str]]]:
    """Return full text and per-page texts using pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, []
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception:
        return None, []
    pages: list[tuple[int, str]] = []
    parts: list[str] = []
    for i, page in enumerate(reader.pages):
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        t = t.strip()
        if t:
            pages.append((i + 1, t))
            parts.append(t)
    text = "\n\n".join(parts)
    return (text if len(text.strip()) >= 8 else None), pages


def _decode_docx(data: bytes) -> str | None:
    try:
        from docx import Document as DocxDocument
    except ImportError:
        return None
    try:
        doc = DocxDocument(io.BytesIO(data))
    except Exception:
        return None
    parts = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    text = "\n".join(parts)
    return text if len(text.strip()) >= 8 else None


def _decode_text(
    data: bytes, content_type: str | None, filename: str | None
) -> tuple[str | None, list[tuple[int, str]]]:
    ct = (content_type or "").lower()
    name = (filename or "").lower()

    if ct.startswith("text/") or ct in ("", "application/json") or name.endswith(".txt"):
        return _decode_plain(data), []

    if "pdf" in ct or name.endswith(".pdf"):
        return _decode_pdf(data)

    if (
        "wordprocessingml" in ct
        or ct == "application/msword"
        or name.endswith(".docx")
        or name.endswith(".doc")
    ):
        return _decode_docx(data), []

    if ct.startswith("image/"):
        # OCR is intentionally not run unless a validated provider is wired.
        _ = _ocr_enabled()
        return None, []

    # Unknown type: try plain decode only
    return _decode_plain(data), []


def _page_ref_for_offset(
    text: str, start: int, pages: list[tuple[int, str]]
) -> tuple[str, bool]:
    if pages:
        # Map character offset into concatenated page texts
        cursor = 0
        for num, page_text in pages:
            end = cursor + len(page_text)
            if start <= end:
                return f"page:{num}", False
            cursor = end + 2  # account for \n\n join
        return f"page:{pages[-1][0]}", True
    prefix = text[:start]
    if "\f" in prefix:
        return f"page:{prefix.count(chr(12)) + 1}", False
    return f"approx_page:{start // 3000 + 1}", True


def extract_facts_from_bytes(
    data: bytes,
    *,
    content_type: str | None = None,
    filename: str | None = None,
) -> list[ExtractedFact]:
    """Return candidate facts grounded in source text only."""
    text, pages = _decode_text(data, content_type, filename)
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
            if re.search(r"(?i)^(n/?a|none|tbd|todo|xxx+)$", value):
                continue
            dedupe = (key, value.lower())
            if dedupe in seen:
                continue
            seen.add(dedupe)
            start = m.start()
            page_ref, approx = _page_ref_for_offset(text, start, pages)
            excerpt = text[max(0, start - 40) : start + len(m.group(0)) + 40].strip()
            found.append(
                ExtractedFact(
                    fact_key=key,
                    fact_value=value[:500],
                    page_ref=page_ref,
                    excerpt=excerpt[:400],
                    confidence=conf,
                    page_ref_approximate=approx,
                )
            )
            if len(found) >= 40:
                return found

    return found
