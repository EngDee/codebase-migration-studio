"""Eligibility Analyst — deterministic structured assessment."""
from __future__ import annotations

from app.agents.prompts import ELIGIBILITY_SYSTEM
from app.agents.schemas import (
    EligibilityCriterion,
    EligibilityResult,
    OpportunitySnapshot,
    ProfileSnapshot,
)


def _haystack(opp: OpportunitySnapshot) -> str:
    return " ".join(
        x for x in [opp.title, opp.funder or "", opp.summary or "", opp.opportunity_type] if x
    ).lower()


def assess_eligibility(profile: ProfileSnapshot, opportunity: OpportunitySnapshot) -> EligibilityResult:
    """Score fit using only explicit profile fields vs opportunity text."""
    _ = ELIGIBILITY_SYSTEM  # documented contract for future LLM path
    text = _haystack(opportunity)
    criteria: list[EligibilityCriterion] = []
    warnings: list[str] = []

    if opportunity.verification_status == "sample":
        warnings.append("Opportunity is SAMPLE data — not a verified open call.")
    if opportunity.verification_status == "unverified":
        warnings.append("Opportunity is unverified — treat eligibility as provisional.")

    # Instrument transparency
    instrument = (opportunity.opportunity_type or "other").lower()
    if instrument != "grant":
        warnings.append(f"Instrument type is '{instrument}', not a pure grant.")

    # Sector overlap (only if both sides have signals)
    sector = (profile.sector or "").lower()
    if not sector:
        criteria.append(
            EligibilityCriterion(
                id="sector",
                label="Sector alignment",
                status="unknown",
                note="Profile sector not set",
            )
        )
    elif not (opportunity.summary or "").strip() and sector not in text:
        criteria.append(
            EligibilityCriterion(
                id="sector",
                label="Sector alignment",
                status="unknown",
                profile_citation=f"sector={profile.sector}",
                note="Opportunity text too thin to confirm sector fit",
            )
        )
    else:
        # token overlap on simple keywords from sector string
        tokens = [t for t in sector.replace("&", " ").split() if len(t) > 3]
        hit = any(t in text for t in tokens) if tokens else False
        criteria.append(
            EligibilityCriterion(
                id="sector",
                label="Sector alignment",
                status="matched" if hit else "unmatched",
                profile_citation=f"sector={profile.sector}",
                opportunity_citation=(opportunity.summary or opportunity.title)[:240],
            )
        )

    # Geography — only match if country appears in opportunity text
    country = (profile.country or "").strip()
    if not country:
        criteria.append(
            EligibilityCriterion(
                id="geography",
                label="Geography",
                status="unknown",
                note="Profile country not set",
            )
        )
    elif country.lower() in text:
        criteria.append(
            EligibilityCriterion(
                id="geography",
                label="Geography",
                status="matched",
                profile_citation=f"country={country}",
                opportunity_citation=f"Mentions {country}",
            )
        )
    elif not (opportunity.summary or "").strip():
        criteria.append(
            EligibilityCriterion(
                id="geography",
                label="Geography",
                status="unknown",
                profile_citation=f"country={country}",
                note="No opportunity summary to check geography",
            )
        )
    else:
        criteria.append(
            EligibilityCriterion(
                id="geography",
                label="Geography",
                status="unknown",
                profile_citation=f"country={country}",
                opportunity_citation=(opportunity.summary or "")[:240],
                note="Country not explicitly mentioned in opportunity text",
            )
        )

    # Stage — unknown unless both have language
    stage = (profile.stage or "").lower()
    if not stage:
        criteria.append(
            EligibilityCriterion(
                id="stage",
                label="Stage fit",
                status="unknown",
                note="Profile stage not set",
            )
        )
    else:
        stage_tokens = [t for t in stage.replace("/", " ").split() if len(t) > 3]
        hit = any(t in text for t in stage_tokens)
        criteria.append(
            EligibilityCriterion(
                id="stage",
                label="Stage fit",
                status="matched" if hit else "unknown",
                profile_citation=f"stage={profile.stage}",
                opportunity_citation=(opportunity.summary or opportunity.title)[:240],
                note=None if hit else "Stage not clearly addressed in opportunity text",
            )
        )

    # Source sufficiency
    thin = not (opportunity.summary and len(opportunity.summary.strip()) > 40)
    if thin:
        criteria.append(
            EligibilityCriterion(
                id="source_depth",
                label="Source sufficiency",
                status="unknown",
                opportunity_citation=(opportunity.summary or opportunity.title)[:240],
                note="Opportunity summary missing or very short",
            )
        )
        overall: EligibilityResult | None = None
        score = 0
        overall_status = "insufficient_data"
    else:
        matched = sum(1 for c in criteria if c.status == "matched")
        unmatched = sum(1 for c in criteria if c.status == "unmatched")
        unknown = sum(1 for c in criteria if c.status == "unknown")
        score = int(100 * matched / max(len(criteria), 1))
        if unmatched > matched:
            overall_status = "weak_fit"
        elif matched >= 2 and unknown <= 1:
            overall_status = "strong_fit"
        elif matched >= 1:
            overall_status = "partial_fit"
        else:
            overall_status = "insufficient_data"

    return EligibilityResult(
        opportunity_id=opportunity.id,
        instrument_type=instrument,
        overall_status=overall_status,
        score=score,
        criteria=criteria,
        warnings=warnings,
    )
