"""Proposal Writer — structured package grounded in profile, opportunity, confirmed facts."""
from __future__ import annotations

from typing import Any

from app.agents.prompts import PROPOSAL_SYSTEM
from app.agents.schemas import (
    DocumentSnapshot,
    EvidenceRef,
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


def _fact_refs(confirmed_facts: list[dict[str, Any]] | None) -> list[EvidenceRef]:
    refs: list[EvidenceRef] = []
    for f in confirmed_facts or []:
        if not isinstance(f, dict):
            continue
        if not f.get("fact_value"):
            continue
        refs.append(
            EvidenceRef(
                kind="document_fact",
                evidence_id=f.get("id") or f.get("fact_id") or f.get("evidence_id"),
                document_id=f.get("document_id"),
                fact_key=f.get("fact_key"),
                fact_value=str(f.get("fact_value"))[:500],
                page_ref=f.get("page_ref"),
                page_ref_approximate=f.get("page_ref_approximate"),
                excerpt=(str(f["excerpt"])[:400] if f.get("excerpt") else None),
                confirmed_by=f.get("confirmed_by"),
            )
        )
    return refs


def _facts_by_key(refs: list[EvidenceRef], key: str) -> list[EvidenceRef]:
    return [r for r in refs if (r.fact_key or "") == key]


def draft_proposal(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot] | None = None,
    *,
    confirmed_facts: list[dict[str, Any]] | None = None,
) -> ProposalDraft:
    _ = PROPOSAL_SYSTEM
    documents = documents or []
    gaps: list[str] = []
    sections: list[ProposalSection] = []
    all_refs = _fact_refs(confirmed_facts)

    concept_bits = [f"Applicant: {profile.company_name}.", f"Opportunity: {opportunity.title}."]
    concept_evidence: list[EvidenceRef] = []
    if opportunity.funder:
        concept_bits.append(f"Funder stated as {opportunity.funder}.")
    if profile.summary and profile.summary.strip():
        concept_bits.append(profile.summary.strip()[:800])
    else:
        gaps.append("Profile missing summary for concept note")
    reg_refs = _facts_by_key(all_refs, "registration_number")
    if reg_refs:
        r0 = reg_refs[0]
        eid = f" evidence_id={r0.evidence_id}" if r0.evidence_id else ""
        concept_bits.append(
            f"Registration (founder-confirmed{eid}): {r0.fact_value}"
            + (f" [{r0.page_ref}]" if r0.page_ref else "")
            + "."
        )
        concept_evidence.extend(reg_refs[:1])
    sections.append(
        ProposalSection(
            heading="Concept note",
            body=" ".join(concept_bits),
            sources_used=["profile", "opportunity"] + (["document"] if concept_evidence else []),
            gaps=[] if profile.summary else ["summary"],
            evidence=concept_evidence,
        )
    )

    exec_bits = [f"{profile.company_name} seeks support under {opportunity.title}."]
    exec_evidence: list[EvidenceRef] = []
    if profile.country:
        exec_bits.append(f"Country of focus: {profile.country}.")
    else:
        country_refs = _facts_by_key(all_refs, "country")
        if country_refs:
            exec_bits.append(f"Country (from confirmed document fact): {country_refs[0].fact_value}.")
            exec_evidence.extend(country_refs[:1])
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
    year_refs = _facts_by_key(all_refs, "year_founded")
    if year_refs:
        exec_bits.append(f"Year founded (confirmed): {year_refs[0].fact_value}.")
        exec_evidence.extend(year_refs[:1])
    sections.append(
        ProposalSection(
            heading="Executive summary",
            body=" ".join(exec_bits),
            sources_used=["profile", "opportunity"] + (["document"] if exec_evidence else []),
            evidence=exec_evidence,
        )
    )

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

    fin_refs = _facts_by_key(all_refs, "financial_figure")
    if fin_refs:
        lines = [
            "Founder-confirmed financial figures from uploaded documents (not invented):"
        ]
        for r in fin_refs[:5]:
            ref = r.page_ref or "unknown page"
            approx = " (approx)" if r.page_ref_approximate else ""
            eid = f" evidence_id={r.evidence_id}" if r.evidence_id else ""
            lines.append(f"- {r.fact_value} [{ref}{approx}]{eid}")
        sections.append(
            ProposalSection(
                heading="Budget and budget justification",
                body="\n".join(lines),
                sources_used=["document"],
                gaps=[],
                evidence=fin_refs[:5],
            )
        )
    else:
        sections.append(
            ProposalSection(
                heading="Budget and budget justification",
                body=(
                    "[Gap] No budget figures are present in founder-confirmed document facts "
                    "or the applicant profile. Amounts must not be fabricated."
                ),
                sources_used=["profile", "opportunity"],
                gaps=["budget"],
            )
        )
        gaps.append("Budget not invented")

    partner_refs = _facts_by_key(all_refs, "partnership")
    if partner_refs:
        body = "Confirmed partnership mentions from documents:\n" + "\n".join(
            f"- {r.fact_value}"
            + (f" (evidence_id={r.evidence_id})" if r.evidence_id else "")
            for r in partner_refs[:5]
        )
        sections.append(
            ProposalSection(
                heading="Partnerships and collaborators",
                body=body,
                sources_used=["document"],
                evidence=partner_refs[:5],
            )
        )
    else:
        sections.append(
            _gap_section(
                "Partnerships and collaborators",
                "No founder-confirmed partnership facts on file.",
            )
        )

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

    if documents:
        listing = ", ".join(f"{d.filename} ({d.category})" for d in documents)
        checklist = f"On file: {listing}."
    else:
        checklist = "No documents uploaded yet."
        gaps.append("No documents uploaded")
    if all_refs:
        checklist += f" Confirmed document facts available: {len(all_refs)}."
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
            evidence=all_refs[:10],
        )
    )

    sections.append(
        ProposalSection(
            heading="Claims not made",
            body=(
                "This package does not invent budgets, impact metrics, partnerships, registrations, "
                "or past awards beyond founder-confirmed document facts listed above. "
                "Founder must add only verifiable facts before approval."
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
        evidence_used=all_refs,
    )
