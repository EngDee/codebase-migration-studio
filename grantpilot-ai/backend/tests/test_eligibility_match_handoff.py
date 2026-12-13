from app.agents.eligibility import assess_eligibility_from_models
from app.models import FundingOpportunity, StartupProfile


def test_eligibility_includes_match_score():
    profile = StartupProfile(
        id="p1",
        organisation_id="o1",
        company_name="Green Co",
        country="Kenya",
        sector="climate energy",
        stage="seed",
        summary="Climate SME",
    )
    opp = FundingOpportunity(
        id="opp1",
        title="Climate adaptation grant",
        countries="KE,NG",
        sectors="climate,agriculture",
        summary="Support for climate SMEs in East Africa with detailed programme notes that exceed forty characters.",
        verification_status="verified",
        opportunity_type="grant",
    )
    result = assess_eligibility_from_models(profile, opp)
    assert result.match_score is not None
    assert result.match_band is not None
    assert result.score >= 0
    assert any(c.id == "geography" for c in result.criteria)
