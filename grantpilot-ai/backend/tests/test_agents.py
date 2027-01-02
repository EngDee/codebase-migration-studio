"""Agent structured I/O — no invention; quality blocks risky drafts."""
from app.agents.eligibility import assess_eligibility
from app.agents.proposal import draft_proposal
from app.agents.quality import review_draft
from app.agents.schemas import (
    DocumentSnapshot,
    OpportunitySnapshot,
    ProfileSnapshot,
    ProposalDraft,
    ProposalSection,
)


def test_eligibility_insufficient_without_summary():
    profile = ProfileSnapshot(
        company_name="Acme Coop",
        country="Kenya",
        sector="Agriculture & food systems",
        stage="Seed",
    )
    opp = OpportunitySnapshot(
        id="o1",
        title="Some Call",
        opportunity_type="grant",
        summary=None,
        verification_status="unverified",
    )
    result = assess_eligibility(profile, opp)
    assert result.overall_status == "insufficient_data"
    assert result.instrument_type == "grant"


def test_eligibility_matches_country_in_text():
    profile = ProfileSnapshot(
        company_name="Acme",
        country="Kenya",
        sector="Climate & environment",
        stage="Early stage",
        summary="We work on climate adaptation.",
    )
    opp = OpportunitySnapshot(
        id="o2",
        title="Climate window",
        opportunity_type="grant",
        summary=(
            "This programme supports climate adaptation projects in Kenya and the wider region. "
            "Early stage organisations may apply. Additional sentences ensure source depth for analysis."
        ),
        verification_status="unverified",
    )
    result = assess_eligibility(profile, opp)
    assert result.overall_status in ("strong_fit", "partial_fit")
    geo = next(c for c in result.criteria if c.id == "geography")
    assert geo.status == "matched"


def test_proposal_does_not_invent_summary():
    profile = ProfileSnapshot(company_name="Acme", country="Kenya")
    opp = OpportunitySnapshot(
        id="o3",
        title="[SAMPLE] Test",
        opportunity_type="prize",
        summary="Prize for youth enterprises.",
    )
    draft = draft_proposal(profile, opp, [])
    assert any("[Gap]" in s.body for s in draft.sections)
    assert any("summary" in g.lower() for g in draft.gaps_summary)
    assert draft.instrument_type == "prize"


def test_proposal_lists_documents_only_by_metadata():
    profile = ProfileSnapshot(company_name="Acme", summary="We grow regenerative coffee.")
    opp = OpportunitySnapshot(
        id="o4",
        title="Agri call",
        opportunity_type="grant",
        summary="Support for regenerative agriculture among cooperatives.",
    )
    draft = draft_proposal(profile, opp, [DocumentSnapshot(filename="pitch.pdf", category="plan")])
    doc_section = next(s for s in draft.sections if "document" in s.heading.lower() or "Supporting" in s.heading)
    assert "pitch.pdf" in doc_section.body


def test_quality_blocks_unsourced_money_claim():
    draft = ProposalDraft(
        opportunity_id="o5",
        title="Bad draft",
        instrument_type="grant",
        sections=[
            ProposalSection(
                heading="Impact",
                body="We have raised USD 2,000,000 and improved yields by 40%.",
                sources_used=["profile"],
            )
        ],
        gaps_summary=[],
    )
    review = review_draft(draft)
    assert review.approved_for_pending is False
    assert review.risk_level == "high"
    assert any(f.code in ("currency_claim", "percent_claim") for f in review.flags)


def test_quality_allows_gap_honest_draft():
    """Without trusted evidence IDs, review is advisory and does not authorize pending."""
    draft = draft_proposal(
        ProfileSnapshot(company_name="Acme"),
        OpportunitySnapshot(
            id="o6",
            title="Call",
            opportunity_type="grant",
            summary="A reasonably long opportunity summary for cooperatives working on soil health and training.",
        ),
        [],
    )
    review = review_draft(draft)
    assert review.mode == "advisory"
    assert review.approved_for_pending is False
    # Honest [Gap] sections must not be treated as fabricated claims
    fabrication_codes = {
        "currency_claim",
        "percent_claim",
        "large_number_claim",
        "unverified_verb_claim",
        "registration_unverified",
    }
    assert not any(f.code in fabrication_codes for f in review.flags)


def test_quality_gap_honest_draft_validated_empty_trust():
    """Validated path with empty trusted set: gap-honest draft has no documentary claims."""
    draft = draft_proposal(
        ProfileSnapshot(company_name="Acme"),
        OpportunitySnapshot(
            id="o6b",
            title="Call",
            opportunity_type="grant",
            summary="A reasonably long opportunity summary for cooperatives working on soil health and training.",
        ),
        [],
    )
    review = review_draft(draft, trusted_evidence_ids=set())
    assert review.mode == "validated"
    assert review.approved_for_pending is True
    fabrication_codes = {
        "currency_claim",
        "percent_claim",
        "large_number_claim",
        "unverified_verb_claim",
        "registration_unverified",
    }
    assert not any(f.code in fabrication_codes for f in review.flags)
