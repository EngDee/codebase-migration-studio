"""Quality Officer — block drafts with high fabrication risk."""
from __future__ import annotations

import re

from app.agents.prompts import QUALITY_SYSTEM
from app.agents.schemas import ProposalDraft, QualityFlag, QualityReview

# Heuristic phrases that often signal invented quantitative claims
RISKY_PATTERNS = [
    (r"\b\d{1,3}\s*%\b", "percent_claim"),
    (r"\b(USD|KES|EUR|GBP)\s*[\d,]+", "currency_claim"),
    (r"\b\d+\s*(million|billion)\b", "large_number_claim"),
    (r"\bwe (will|have) (partnered|raised|impacted)\b", "unverified_verb_claim"),
]


def review_draft(draft: ProposalDraft) -> QualityReview:
    _ = QUALITY_SYSTEM
    flags: list[QualityFlag] = []

    for section in draft.sections:
        body = section.body or ""
        # Gap sections are honest — not fabrication
        if body.strip().startswith("[Gap]"):
            continue
        if not section.sources_used:
            flags.append(
                QualityFlag(
                    severity="high",
                    code="missing_sources",
                    message=f"Section '{section.heading}' has no sources_used",
                    excerpt=body[:160],
                )
            )
        for pattern, code in RISKY_PATTERNS:
            if re.search(pattern, body, re.I):
                # Only flag if section claims profile-only numbers without document support
                if "document" not in section.sources_used:
                    flags.append(
                        QualityFlag(
                            severity="high",
                            code=code,
                            message=f"Possible quantitative/unverified claim in '{section.heading}' without document source",
                            excerpt=body[:160],
                        )
                    )

    if not draft.sections:
        flags.append(
            QualityFlag(
                severity="high",
                code="empty_draft",
                message="Draft has no sections",
            )
        )

    # Many gaps → medium risk but still allow pending if no high flags
    if len(draft.gaps_summary) >= 3:
        flags.append(
            QualityFlag(
                severity="medium",
                code="many_gaps",
                message="Draft has multiple information gaps; founder input required",
            )
        )

    high = any(f.severity == "high" for f in flags)
    medium = any(f.severity == "medium" for f in flags)
    risk: str = "high" if high else "medium" if medium else "low"

    return QualityReview(
        opportunity_id=draft.opportunity_id,
        approved_for_pending=not high,
        risk_level=risk,  # type: ignore[arg-type]
        flags=flags,
    )
