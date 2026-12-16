"""Quality Officer — block drafts with high fabrication risk.

Section-level evidence only. Global evidence_used is an audit index, not proof
for every section. Without trusted_evidence_ids (DB-validated), the review is
advisory: client-supplied evidence IDs are not treated as verified.
"""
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

# Require number/no/# so checklist text like "registration certificate" does not match.
REGISTRATION_CLAIM = re.compile(
    r"(?i)\b(registration|certificate)\s*(number|no\.?|#)\s*[:#]?\s*[A-Z0-9][A-Z0-9./-]{3,}",
)


def review_draft(
    draft: ProposalDraft,
    *,
    trusted_evidence_ids: set[str] | frozenset[str] | None = None,
) -> QualityReview:
    """Review draft for fabrication risk.

    Args:
        draft: Proposal draft to review.
        trusted_evidence_ids: When provided, only these evidence IDs (resolved to
            confirmed DocumentFact rows for the authenticated org) count as
            support. When None, the review is advisory: client-supplied evidence
            IDs do not authorize pending approval for documentary claims.
    """
    _ = QUALITY_SYSTEM
    flags: list[QualityFlag] = []
    advisory = trusted_evidence_ids is None
    trusted = frozenset(trusted_evidence_ids or ())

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

        section_evidence_ids = {
            e.evidence_id
            for e in (section.evidence or [])
            if e.evidence_id and e.kind == "document_fact"
        }
        # Section-level only — never inherit global evidence_used from other sections.
        if advisory:
            has_linked_evidence = False
        else:
            has_linked_evidence = bool(section_evidence_ids & trusted)

        section_confirmed_values = {
            (e.fact_value or "").strip().lower()
            for e in (section.evidence or [])
            if e.kind == "document_fact"
            and e.fact_value
            and (advisory or (e.evidence_id in trusted))
        }

        has_doc_source = "document" in section.sources_used

        for pattern, code in RISKY_PATTERNS:
            if re.search(pattern, body, re.I):
                if not has_linked_evidence:
                    flags.append(
                        QualityFlag(
                            severity="high",
                            code=code,
                            message=(
                                f"Possible quantitative/unverified claim in '{section.heading}' "
                                "without linked section document evidence"
                            ),
                            excerpt=body[:160],
                        )
                    )

        if REGISTRATION_CLAIM.search(body) and not has_linked_evidence:
            body_l = body.lower()
            if not any(v and v in body_l for v in section_confirmed_values):
                flags.append(
                    QualityFlag(
                        severity="high",
                        code="registration_unverified",
                        message=(
                            f"Registration-style claim in '{section.heading}' "
                            "without confirmed section document evidence"
                        ),
                        excerpt=body[:160],
                    )
                )

        # Section cites document but provides no section evidence refs — medium risk
        if has_doc_source and not section_evidence_ids:
            flags.append(
                QualityFlag(
                    severity="medium",
                    code="document_source_without_evidence",
                    message=(
                        f"Section '{section.heading}' lists document source "
                        "but has no section-level evidence references"
                    ),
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

    if len(draft.gaps_summary) >= 3:
        flags.append(
            QualityFlag(
                severity="medium",
                code="many_gaps",
                message="Draft has multiple information gaps; founder input required",
            )
        )

    if advisory:
        flags.append(
            QualityFlag(
                severity="medium",
                code="advisory_unvalidated_evidence",
                message=(
                    "Quality review is advisory: evidence IDs were not validated "
                    "against organisation document facts. Persist via application "
                    "draft flow for authoritative pending-approval gating."
                ),
            )
        )

    high = any(f.severity == "high" for f in flags)
    medium = any(f.severity == "medium" for f in flags)
    risk: str = "high" if high else "medium" if medium else "low"

    return QualityReview(
        opportunity_id=draft.opportunity_id,
        # Authoritative pending approval only when trusted ids supplied and no high flags
        approved_for_pending=not high and not advisory,
        risk_level=risk,  # type: ignore[arg-type]
        flags=flags,
        mode="advisory" if advisory else "validated",
    )
