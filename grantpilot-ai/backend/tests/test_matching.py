"""Deterministic matching scores."""
from app.models import FundingOpportunity, StartupProfile
from app.services.matching import score_match


def test_strong_geo_sector_match():
    profile = StartupProfile(
        id="p1",
        organisation_id="o1",
        company_name="Green Co",
        country="Kenya",
        sector="climate,energy",
        stage="seed",
    )
    opp = FundingOpportunity(
        id="opp1",
        title="Climate adaptation grant",
        countries="KE,NG,GH",
        sectors="climate,agriculture",
        verification_status="verified",
        summary="Support for climate SMEs",
        opportunity_type="grant",
    )
    result = score_match(profile, opp)
    assert result.score >= 0.45
    assert result.band in ("strong", "moderate")
    assert any(r.code == "geography" for r in result.reasons)


def test_rejected_is_zero():
    profile = StartupProfile(
        id="p1", organisation_id="o1", company_name="X", country="Kenya", sector="tech"
    )
    opp = FundingOpportunity(
        id="opp2",
        title="Anything",
        verification_status="rejected",
        opportunity_type="grant",
    )
    assert score_match(profile, opp).score == 0.0


def test_missing_profile_unknown():
    opp = FundingOpportunity(
        id="opp3", title="T", verification_status="verified", opportunity_type="grant"
    )
    r = score_match(None, opp)
    assert r.band == "unknown"
    assert r.score == 0.0
