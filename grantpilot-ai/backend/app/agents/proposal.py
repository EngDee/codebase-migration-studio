"""Proposal Writer — drafts only from provided snapshots; gaps over invention."""
from __future__ import annotations

from app.agents.prompts import PROPOSAL_SYSTEM
from app.agents.schemas import (
    DocumentSnapshot,
    OpportunitySnapshot,
    ProfileSnapshot,
    ProposalDraft,
    ProposalSection,
)


def draft_proposal(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot] | None = None,
) -> ProposalDraft:
    _ = PROPOSAL_SYSTEM
    documents = documents or []
    gaps: list[str] = []
    sections: list[ProposalSection] = []

    # Organisation
    org_body = f"{profile.company_name} is the applicant organisation."
    org_gaps = []
    if profile.country:
        org_body += f" Country of focus stated in profile: {profile.country}."
    else:
        org_gaps.append("country")
        gaps.append("Profile missing country")
    if profile.sector:
        org_body += f" Sector stated in profile: {profile.sector}."
    else:
        org_gaps.append("sector")
        gaps.append("Profile missing sector")
    if profile.stage:
        org_body += f" Stage stated in profile: {profile.stage}."
    else:
        org_gaps.append("stage")
    sections.append(
        ProposalSection(
            heading="Organisation",
            body=org_body,
            sources_used=["profile"],
            gaps=org_gaps,
        )
    )

    # Mission / summary — only if provided
    if profile.summary and profile.summary.strip():
        sections.append(
            ProposalSection(
                heading="Mission and activities",
                body=profile.summary.strip(),
                sources_used=["profile"],
            )
        )
    else:
        gaps.append("Profile missing summary — mission section not invented")
        sections.append(
            ProposalSection(
                heading="Mission and activities",
                body="[Gap] No organisation summary on profile; founder must supply factual text.",
                sources_used=["profile"],
                gaps=["summary"],
            )
        )

    # Opportunity alignment — only restate opportunity text
    opp_bits = [opportunity.title]
    if opportunity.funder:
        opp_bits.append(f"Funder stated as {opportunity.funder}.")
    if opportunity.summary:
        opp_bits.append(opportunity.summary.strip())
    else:
        gaps.append("Opportunity has no summary — alignment limited")
    sections.append(
        ProposalSection(
            heading="Alignment with opportunity",
            body=" ".join(opp_bits),
            sources_used=["opportunity"],
            gaps=[] if opportunity.summary else ["opportunity_summary"],
        )
    )

    # Documents — metadata only (no file content extraction in this slice)
    if documents:
        listing = ", ".join(f"{d.filename} ({d.category})" for d in documents)
        sections.append(
            ProposalSection(
                heading="Supporting documents on file",
                body=f"The organisation has uploaded: {listing}. Content not paraphrased beyond filenames in this draft mode.",
                sources_used=["document"],
            )
        )
    else:
        gaps.append("No documents uploaded")
        sections.append(
            ProposalSection(
                heading="Supporting documents on file",
                body="[Gap] No documents uploaded for this organisation yet.",
                sources_used=["document"],
                gaps=["documents"],
            )
        )

    # Explicit non-claims
    sections.append(
        ProposalSection(
            heading="Claims not made",
            body=(
                "This draft does not invent budgets, impact metrics, partnerships, registrations, "
                "or past awards. Founder must add only verifiable facts before approval."
            ),
            sources_used=["profile", "opportunity"],
        )
    )

    return ProposalDraft(
        opportunity_id=opportunity.id,
        title=f"Draft: {profile.company_name} — {opportunity.title}",
        sections=sections,
        gaps_summary=gaps,
        instrument_type=(opportunity.opportunity_type or "other").lower(),
    )
