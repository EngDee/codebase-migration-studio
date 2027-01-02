"""Eligibility Analyst — deterministic structured assessment + match handoff."""
from __future__ import annotations

from app.agents.prompts import ELIGIBILITY_SYSTEM
from app.agents.schemas import (
    EligibilityCriterion,
    EligibilityResult,
    OpportunitySnapshot,
    ProfileSnapshot,
)
from app.services.matching import MatchResult, score_match
from app.models import FundingOpportunity, StartupProfile


def _haystack(opp: OpportunitySnapshot) -> str:
    return " ".join(
        x
        for x in [
            opp.title,
            opp.funder or "",
            opp.summary or "",
            opp.opportunity_type,
            opp.countries or "",
            opp.sectors or "",
            opp.eligibility_text or "",
        ]
        if x
    ).lower()


def assess_eligibility(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    *,
    match: MatchResult | None = None,
) -> EligibilityResult:
    """Score fit using profile fields vs opportunity text/structured fields.

    Optional `match` injects ranking signals; it does not override criterion evidence.
    """
    _ = ELIGIBILITY_SYSTEM
    text = _haystack(opportunity)
    criteria: list[EligibilityCriterion] = []
    warnings: list[str] = []

    if opportunity.verification_status == "sample":
        warnings.append("Opportunity is SAMPLE data — not a verified open call.")
    if opportunity.verification_status == "unverified":
        warnings.append("Opportunity is unverified — treat eligibility as provisional.")
    if opportunity.verification_status == "rejected":
        warnings.append("Opportunity was rejected in verification — do not apply.")

    instrument = (opportunity.opportunity_type or "other").lower()
    if instrument != "grant":
        warnings.append(f"Instrument type is '{instrument}', not a pure grant.")

    # Sector — structured sectors field preferred over free text
    sector = (profile.sector or "").lower()
    sector_field = (opportunity.sectors or "").lower()
    if not sector:
        criteria.append(
            EligibilityCriterion(
                id="sector",
                label="Sector alignment",
                status="unknown",
                note="Profile sector not set",
            )
        )
    else:
        tokens = [t for t in sector.replace("&", " ").replace(",", " ").split() if len(t) > 3]
        hit_struct = any(t in sector_field for t in tokens) if sector_field and tokens else False
        hit_text = any(t in text for t in tokens) if tokens else False
        hit = hit_struct or hit_text
        if hit:
            criteria.append(
                EligibilityCriterion(
                    id="sector",
                    label="Sector alignment",
                    status="matched",
                    profile_citation=f"sector={profile.sector}",
                    opportunity_citation=(opportunity.sectors or opportunity.summary or opportunity.title)[:240],
                )
            )
        elif not sector_field and not (opportunity.summary or "").strip():
            criteria.append(
                EligibilityCriterion(
                    id="sector",
                    label="Sector alignment",
                    status="unknown",
                    profile_citation=f"sector={profile.sector}",
                    note="Opportunity sectors/summary too thin to confirm fit",
                )
            )
        else:
            criteria.append(
                EligibilityCriterion(
                    id="sector",
                    label="Sector alignment",
                    status="unmatched",
                    profile_citation=f"sector={profile.sector}",
                    opportunity_citation=(opportunity.sectors or opportunity.summary or opportunity.title)[:240],
                )
            )

    # Geography — structured countries preferred
    country = (profile.country or "").strip()
    countries_field = (opportunity.countries or "").lower()
    if not country:
        criteria.append(
            EligibilityCriterion(
                id="geography",
                label="Geography",
                status="unknown",
                note="Profile country not set",
            )
        )
    else:
        cl = country.lower()
        # ISO-ish: Kenya → ke heuristic
        aliases = {cl, cl[:2] if len(cl) >= 2 else cl}
        if "kenya" in cl:
            aliases.add("ke")
        if "nigeria" in cl:
            aliases.add("ng")
        if "ghana" in cl:
            aliases.add("gh")
        if "south africa" in cl:
            aliases.add("za")
        hit_struct = any(a in countries_field for a in aliases) if countries_field else False
        hit_text = cl in text or any(a in text for a in aliases if len(a) > 2)
        if hit_struct or hit_text:
            criteria.append(
                EligibilityCriterion(
                    id="geography",
                    label="Geography",
                    status="matched",
                    profile_citation=f"country={country}",
                    opportunity_citation=(opportunity.countries or f"Mentions {country}")[:240],
                )
            )
        elif not countries_field and not (opportunity.summary or "").strip():
            criteria.append(
                EligibilityCriterion(
                    id="geography",
                    label="Geography",
                    status="unknown",
                    profile_citation=f"country={country}",
                    note="No structured geography or summary to check",
                )
            )
        else:
            criteria.append(
                EligibilityCriterion(
                    id="geography",
                    label="Geography",
                    status="unknown",
                    profile_citation=f"country={country}",
                    opportunity_citation=(opportunity.countries or opportunity.summary or "")[:240],
                    note="Country not explicitly listed; inconclusive",
                )
            )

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

    thin = not (
        (opportunity.summary and len(opportunity.summary.strip()) > 40)
        or (opportunity.eligibility_text and len(opportunity.eligibility_text.strip()) > 40)
        or (opportunity.countries and opportunity.sectors)
    )
    if thin:
        criteria.append(
            EligibilityCriterion(
                id="source_depth",
                label="Source sufficiency",
                status="unknown",
                opportunity_citation=(opportunity.summary or opportunity.title)[:240],
                note="Opportunity evidence missing or very short",
            )
        )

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

    # Handoff: blend informational match score into warnings / optional fields only
    match_score = match.score if match else None
    match_band = match.band if match else None
    match_gaps = list(match.gaps) if match else []
    if match and match.band == "strong" and overall_status == "insufficient_data":
        warnings.append(
            f"Match rank is strong ({match.score}) but formal eligibility evidence is thin — review source."
        )
    if match and match.band == "weak" and overall_status == "strong_fit":
        warnings.append(
            "Eligibility heuristics look strong but match rank is weak — check geography/sector fields."
        )
    if match:
        for g in match.gaps[:3]:
            if g not in match_gaps:
                match_gaps.append(g)

    return EligibilityResult(
        opportunity_id=opportunity.id,
        instrument_type=instrument,
        overall_status=overall_status,
        score=score,
        criteria=criteria,
        warnings=warnings,
        match_score=match_score,
        match_band=match_band,
        match_gaps=match_gaps,
    )


def assess_eligibility_from_models(
    profile: StartupProfile,
    opportunity: FundingOpportunity,
) -> EligibilityResult:
    """Convenience: build snapshots + match score, then assess."""
    snap_p = ProfileSnapshot(
        company_name=profile.company_name,
        country=profile.country,
        sector=profile.sector,
        stage=profile.stage,
        summary=profile.summary,
    )
    snap_o = OpportunitySnapshot(
        id=opportunity.id,
        title=opportunity.title,
        funder=opportunity.funder,
        opportunity_type=opportunity.opportunity_type,
        summary=opportunity.summary,
        source_url=opportunity.source_url,
        verification_status=opportunity.verification_status,
        countries=opportunity.countries,
        sectors=opportunity.sectors,
        eligibility_text=opportunity.eligibility_text,
    )
    match = score_match(profile, opportunity)
    return assess_eligibility(snap_p, snap_o, match=match)
