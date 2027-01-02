"""Deterministic profile ↔ opportunity matching (no invented eligibility)."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.models import FundingOpportunity, StartupProfile


@dataclass
class MatchReason:
    code: str
    detail: str
    weight: float


@dataclass
class MatchResult:
    opportunity_id: str
    score: float
    band: str  # strong | moderate | weak | unknown
    reasons: list[MatchReason] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)


def _tokens(value: str | None) -> set[str]:
    if not value:
        return set()
    parts = []
    for chunk in value.replace(";", ",").split(","):
        t = chunk.strip().lower()
        if t:
            parts.append(t)
    # also split on whitespace for free-text sectors
    if len(parts) == 1 and " " in parts[0]:
        parts = [p for p in parts[0].split() if len(p) > 2]
    return set(parts)


def _country_match(profile_country: str | None, opp_countries: str | None) -> tuple[float, str | None, str | None]:
    """Return (score 0-1, reason, gap)."""
    if not profile_country:
        return 0.0, None, "Profile country not set"
    if not opp_countries:
        return 0.3, "Opportunity does not list country restrictions (inconclusive)", None
    pc = profile_country.strip().lower()
    codes = {c.strip().lower() for c in opp_countries.replace(";", ",").split(",") if c.strip()}
    # region-ish tokens
    if pc in codes or any(pc in c or c in pc for c in codes):
        return 1.0, f"Country/region aligns ({profile_country})", None
    # common regional labels
    africa = {"ke", "kenya", "ng", "nigeria", "gh", "ghana", "za", "south africa", "africa", "east africa"}
    if codes & africa and (pc in africa or "africa" in pc):
        return 0.85, "Regional Africa alignment", None
    return 0.0, None, f"Country {profile_country} not listed in opportunity geography"


def _sector_match(profile_sector: str | None, opp_sectors: str | None, text_blob: str) -> tuple[float, str | None, str | None]:
    if not profile_sector:
        return 0.0, None, "Profile sector not set"
    pt = _tokens(profile_sector)
    ot = _tokens(opp_sectors) if opp_sectors else set()
    blob = text_blob.lower()
    hits = [t for t in pt if t in ot or t in blob]
    if hits:
        return min(1.0, 0.4 + 0.2 * len(hits)), f"Sector overlap: {', '.join(hits[:4])}", None
    if not opp_sectors:
        return 0.25, "Opportunity sectors unspecified (inconclusive)", None
    return 0.0, None, f"No sector overlap for '{profile_sector}'"


def score_match(profile: StartupProfile | None, opp: FundingOpportunity) -> MatchResult:
    """Score 0–1. Unknown/missing data lowers confidence; never claims eligibility."""
    if profile is None:
        return MatchResult(
            opportunity_id=opp.id,
            score=0.0,
            band="unknown",
            gaps=["Startup profile required for matching"],
        )

    reasons: list[MatchReason] = []
    gaps: list[str] = []
    weights: list[tuple[float, float]] = []  # (score, weight)

    # Verification trust
    if opp.verification_status == "verified":
        reasons.append(MatchReason("verified", "Human-verified opportunity", 0.15))
        weights.append((1.0, 0.15))
    elif opp.verification_status == "sample":
        reasons.append(MatchReason("sample", "Sample/demo opportunity — not production funding", 0.05))
        weights.append((0.5, 0.05))
    elif opp.verification_status == "rejected":
        return MatchResult(
            opportunity_id=opp.id,
            score=0.0,
            band="weak",
            gaps=["Opportunity rejected in verification queue"],
        )
    else:
        gaps.append("Opportunity not yet human-verified")
        weights.append((0.2, 0.1))

    c_score, c_reason, c_gap = _country_match(profile.country, opp.countries)
    if c_reason:
        reasons.append(MatchReason("geography", c_reason, 0.35))
    if c_gap:
        gaps.append(c_gap)
    weights.append((c_score, 0.35))

    blob = " ".join(filter(None, [opp.title, opp.summary, opp.sectors, opp.eligibility_text]))
    s_score, s_reason, s_gap = _sector_match(profile.sector, opp.sectors, blob)
    if s_reason:
        reasons.append(MatchReason("sector", s_reason, 0.35))
    if s_gap:
        gaps.append(s_gap)
    weights.append((s_score, 0.35))

    # Stage soft signal from summary text only
    if profile.stage and opp.summary:
        st = profile.stage.lower()
        if st in opp.summary.lower():
            reasons.append(MatchReason("stage", f"Stage keyword '{profile.stage}' appears in summary", 0.1))
            weights.append((1.0, 0.1))
        else:
            weights.append((0.3, 0.1))

    total_w = sum(w for _, w in weights) or 1.0
    score = sum(s * w for s, w in weights) / total_w
    score = round(max(0.0, min(1.0, score)), 3)

    if score >= 0.7:
        band = "strong"
    elif score >= 0.45:
        band = "moderate"
    elif score > 0:
        band = "weak"
    else:
        band = "unknown"

    return MatchResult(
        opportunity_id=opp.id,
        score=score,
        band=band,
        reasons=reasons,
        gaps=gaps,
    )


def match_many(
    profile: StartupProfile | None,
    opportunities: list[FundingOpportunity],
    *,
    min_score: float = 0.0,
) -> list[MatchResult]:
    results = [score_match(profile, o) for o in opportunities]
    results = [r for r in results if r.score >= min_score]
    results.sort(key=lambda r: r.score, reverse=True)
    return results
