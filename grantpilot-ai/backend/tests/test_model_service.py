"""Model service labels deterministic vs LLM paths honestly."""
import pytest

from app.agents.schemas import OpportunitySnapshot, ProfileSnapshot
from app.services.model_service import generate_proposal_sync, llm_configured


def test_default_is_deterministic():
    profile = ProfileSnapshot(company_name="Acme", country="Kenya", sector="Agri", summary="We grow.")
    opp = OpportunitySnapshot(
        id="opp-1",
        title="Climate Grant",
        funder="Example",
        opportunity_type="grant",
        summary="Support climate adaptation in East Africa.",
        verification_status="verified",
        countries="KE",
        sectors="agriculture",
    )
    draft = generate_proposal_sync(profile, opp, [])
    assert draft.mode == "deterministic"
    assert draft.sections
    # Gap-honest: budget not invented
    budget = next(s for s in draft.sections if "Budget" in s.heading)
    assert "Gap" in budget.body or budget.gaps


def test_llm_configured_false_without_env(monkeypatch):
    monkeypatch.delenv("GRANTPILOT_LLM_ENABLED", raising=False)
    monkeypatch.delenv("GRANTPILOT_LLM_API_KEY", raising=False)
    monkeypatch.delenv("GRANTPILOT_LLM_BASE_URL", raising=False)
    assert llm_configured() is False
