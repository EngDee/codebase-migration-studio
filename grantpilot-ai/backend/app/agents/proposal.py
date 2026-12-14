"""Proposal Writer — structured package grounded in profile + opportunity only."""
from __future__ import annotations

from app.agents.prompts import PROPOSAL_SYSTEM
from app.agents.schemas import (
    DocumentSnapshot,
    OpportunitySnapshot,
    ProfileSnapshot,
    ProposalDraft,
    ProposalSection,
)


def _gap_section(heading: str, reason: str) -> ProposalSection:
    return ProposalSection(
        heading=heading,
        body=f"[Gap] {reason} Founder must supply verifiable facts; nothing was invented.",
        sources_used=["profile", "opportunity"],
        gaps=[heading.lower().replace(" ", "_")],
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

    # Concept note
    concept_bits = [f"Applicant: {profile.company_name}.", f"Opportunity: {opportunity.title}."]
    if opportunity.funder:
        concept_bits.append(f"Funder stated as {opportunity.funder}.")
    if profile.summary and profile.summary.strip():
        concept_bits.append(profile.summary.strip()[:800])
    else:
        gaps.append("Profile missing summary for concept note")
    sections.append(
        ProposalSection(
            heading="Concept note",
            body=" ".join(concept_bits),
            sources_used=["profile", "opportunity"],
            gaps=[] if profile.summary else ["summary"],
        )
    )

    # Executive summary
    exec_bits = [f"{profile.company_name} seeks support under {opportunity.title}."]
    if profile.country:
        exec_bits.append(f"Country of focus: {profile.country}.")
    else:
        gaps.append("Profile missing country")
    if profile.sector:
        exec_bits.append(f"Sector: {profile.sector}.")
    else:
        gaps.append("Profile missing sector")
    if opportunity.summary:
        exec_bits.append(f"Opportunity text (restated): {opportunity.summary.strip()[:600]}")
    else:
        gaps.append("Opportunity has no summary")
    sections.append(
        ProposalSection(
            heading="Executive summary",
            body=" ".join(exec_bits),
            sources_used=["profile", "opportunity"],
        )
    )

    # Problem statement — only from profile/opportunity text
    if profile.summary and profile.summary.strip():
        sections.append(
            ProposalSection(
                heading="Problem statement",
                body=(
                    "As stated by the applicant profile (not expanded beyond provided facts): "
                    + profile.summary.strip()[:1200]
                ),
                sources_used=["profile"],
            )
        )
    else:
        sections.append(_gap_section("Problem statement", "No applicant summary provided."))
        gaps.append("Problem statement not available without profile summary")

    # Objectives / activities
    sections.append(
        ProposalSection(
            heading="Project objectives and activities",
            body=(
                f"Objectives must align with {opportunity.title}. "
                "Specific measurable activities are not listed in the profile; "
                "founder must define them from verifiable plans."
            ),
            sources_used=["opportunity", "profile"],
            gaps=["objectives", "activities"],
        )
    )
    gaps.append("Objectives and activities not invented")

    sections.append(
        _gap_section(
            "Implementation methodology",
            "No methodology document or detailed plan is on file.",
        )
    )
    gaps.append("Implementation methodology missing")

    sections.append(
        ProposalSection(
            heading="Budget and budget justification",
            body=(
                "[Gap] No budget figures are present in the applicant profile or opportunity "
                "evidence available to this draft. Amounts must not be fabricated."
            ),
            sources_used=["profile", "opportunity"],
            gaps=["budget"],
        )
    )
    gaps.append("Budget not invented")

    sections.append(
        _gap_section("Work plan and milestones", "No work plan or milestone schedule is on file.")
    )
    sections.append(
        _gap_section(
            "Monitoring and evaluation framework",
            "No M&E indicators or baseline data are on file.",
        )
    )
    sections.append(
        _gap_section(
            "Sustainability and impact",
            "No verified impact metrics or sustainability plan is on file.",
        )
    )

    # Supporting-document checklist
    if documents:
        listing = ", ".join(f"{d.filename} ({d.category})" for d in documents)
        checklist = f"On file: {listing}."
    else:
        checklist = "No documents uploaded yet."
        gaps.append("No documents uploaded")
    checklist += (
        " Recommended checklist (status unknown unless uploaded): registration certificate, "
        "financial statements, theory of change, letters of support, CVs of key personnel."
    )
    sections.append(
        ProposalSection(
            heading="Supporting-document checklist",
            body=checklist,
            sources_used=["document"],
            gaps=[] if documents else ["documents"],
        )
    )

    sections.append(
        ProposalSection(
            heading="Claims not made",
            body=(
                "This package does not invent budgets, impact metrics, partnerships, registrations, "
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
