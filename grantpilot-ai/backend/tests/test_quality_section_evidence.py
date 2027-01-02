"""Section-scoped quality evidence — no global fallback; advisory without DB trust."""
from app.agents.quality import review_draft
from app.agents.schemas import EvidenceRef, ProposalDraft, ProposalSection


def _section(heading: str, body: str, **kwargs) -> ProposalSection:
    return ProposalSection(
        heading=heading,
        body=body,
        sources_used=kwargs.get("sources_used", ["profile"]),
        gaps=kwargs.get("gaps", []),
        evidence=kwargs.get("evidence", []),
    )


def test_section_b_unsupported_finance_despite_section_a_evidence():
    """Section A has confirmed evidence; Section B makes an unsupported financial claim."""
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Split",
        instrument_type="grant",
        sections=[
            _section(
                "Concept note",
                "Registration number PVT-OK confirmed.",
                sources_used=["document"],
                evidence=[
                    EvidenceRef(
                        kind="document_fact",
                        evidence_id="fact-reg",
                        fact_key="registration_number",
                        fact_value="PVT-OK",
                    )
                ],
            ),
            _section(
                "Budget",
                "Total budget of USD 250000 for the project.",
                sources_used=["profile"],
            ),
        ],
        gaps_summary=[],
        evidence_used=[
            EvidenceRef(
                kind="document_fact",
                evidence_id="fact-reg",
                fact_key="registration_number",
                fact_value="PVT-OK",
            )
        ],
    )
    review = review_draft(draft, trusted_evidence_ids={"fact-reg"})
    assert review.approved_for_pending is False
    assert any(f.code == "currency_claim" for f in review.flags)


def test_document_source_without_section_evidence():
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Doc source only",
        instrument_type="grant",
        sections=[
            _section(
                "Budget",
                "Narrative without figures.",
                sources_used=["document"],
                evidence=[],
            )
        ],
        gaps_summary=[],
        evidence_used=[
            EvidenceRef(
                kind="document_fact",
                evidence_id="fact-other",
                fact_value="something",
            )
        ],
    )
    review = review_draft(draft, trusted_evidence_ids={"fact-other"})
    assert any(f.code == "document_source_without_evidence" for f in review.flags)


def test_fabricated_section_evidence_id_not_trusted():
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Fake id",
        instrument_type="grant",
        sections=[
            _section(
                "Budget",
                "Confirmed figure USD 50,000 from documents.",
                sources_used=["document"],
                evidence=[
                    EvidenceRef(
                        kind="document_fact",
                        evidence_id="fabricated-id",
                        fact_key="financial_figure",
                        fact_value="USD 50,000",
                    )
                ],
            )
        ],
        gaps_summary=[],
        evidence_used=[],
    )
    # Trusted set does not include fabricated-id
    review = review_draft(draft, trusted_evidence_ids={"real-fact"})
    assert review.approved_for_pending is False
    assert any(f.code == "currency_claim" for f in review.flags)


def test_cross_org_evidence_id_not_in_trusted_set():
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Cross org",
        instrument_type="grant",
        sections=[
            _section(
                "Budget",
                "USD 99,000 claimed.",
                sources_used=["document"],
                evidence=[
                    EvidenceRef(
                        kind="document_fact",
                        evidence_id="other-org-fact",
                        fact_value="USD 99,000",
                    )
                ],
            )
        ],
        gaps_summary=[],
    )
    review = review_draft(draft, trusted_evidence_ids=set())  # empty after org filter
    assert review.approved_for_pending is False
    assert any(f.code == "currency_claim" for f in review.flags)


def test_unconfirmed_fact_not_in_trusted_set():
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Pending",
        instrument_type="grant",
        sections=[
            _section(
                "Budget",
                "USD 10,000 pending confirmation.",
                sources_used=["document"],
                evidence=[
                    EvidenceRef(
                        kind="document_fact",
                        evidence_id="pending-fact",
                        fact_value="USD 10,000",
                    )
                ],
            )
        ],
        gaps_summary=[],
    )
    review = review_draft(draft, trusted_evidence_ids=set())
    assert any(f.code == "currency_claim" for f in review.flags)


def test_valid_section_evidence_supports_claim():
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Grounded",
        instrument_type="grant",
        sections=[
            _section(
                "Budget",
                "Confirmed figure USD 50,000 from documents.",
                sources_used=["document"],
                evidence=[
                    EvidenceRef(
                        kind="document_fact",
                        evidence_id="fact-1",
                        document_id="doc-1",
                        fact_key="financial_figure",
                        fact_value="USD 50,000",
                    )
                ],
            )
        ],
        gaps_summary=[],
        evidence_used=[
            EvidenceRef(
                kind="document_fact",
                evidence_id="fact-1",
                fact_value="USD 50,000",
            )
        ],
    )
    review = review_draft(draft, trusted_evidence_ids={"fact-1"})
    assert not any(f.code == "currency_claim" and f.severity == "high" for f in review.flags)
    assert review.approved_for_pending is True
    assert review.mode == "validated"


def test_global_evidence_cannot_validate_other_section():
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Global only",
        instrument_type="grant",
        sections=[
            _section(
                "Budget",
                "USD 75,000 with no section evidence.",
                sources_used=["document"],
                evidence=[],
            )
        ],
        gaps_summary=[],
        evidence_used=[
            EvidenceRef(
                kind="document_fact",
                evidence_id="fact-global",
                fact_value="USD 75,000",
            )
        ],
    )
    review = review_draft(draft, trusted_evidence_ids={"fact-global"})
    assert any(f.code == "currency_claim" for f in review.flags)
    assert review.approved_for_pending is False


def test_agents_quality_path_is_advisory_not_authoritative():
    """/agents/quality (no trusted ids) cannot present fabricated evidence as verified."""
    draft = ProposalDraft(
        opportunity_id="opp-1",
        title="Client supplied",
        instrument_type="grant",
        sections=[
            _section(
                "Budget",
                "USD 1,000,000 fully funded.",
                sources_used=["document"],
                evidence=[
                    EvidenceRef(
                        kind="document_fact",
                        evidence_id="client-fake",
                        fact_value="USD 1,000,000",
                    )
                ],
            )
        ],
        gaps_summary=[],
    )
    review = review_draft(draft)  # advisory — no trusted_evidence_ids
    assert review.mode == "advisory"
    assert review.approved_for_pending is False
    assert any(f.code == "currency_claim" for f in review.flags)
    assert any(f.code == "advisory_unvalidated_evidence" for f in review.flags)
