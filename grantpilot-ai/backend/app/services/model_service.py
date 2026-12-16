"""Dedicated model service boundary for proposal generation.

Default path is the deterministic gap-honest template engine.
Optional LLM path is only used when GRANTPILOT_LLM_ENABLED=true and an API
key/base URL are configured. Confirmed facts are used on BOTH paths.
"""
from __future__ import annotations

import json
import os
from typing import Any

import httpx

from app.agents.proposal import draft_proposal
from app.agents.schemas import (
    DocumentSnapshot,
    OpportunitySnapshot,
    ProfileSnapshot,
    ProposalDraft,
    ProposalSection,
)
from app.config import get_settings


def llm_configured() -> bool:
    settings = get_settings()
    enabled = (os.getenv("GRANTPILOT_LLM_ENABLED") or "").lower() in ("1", "true", "yes")
    if not enabled:
        enabled = bool(getattr(settings, "GRANTPILOT_LLM_ENABLED", False))
    key = os.getenv("GRANTPILOT_LLM_API_KEY") or getattr(settings, "GRANTPILOT_LLM_API_KEY", None)
    base = os.getenv("GRANTPILOT_LLM_BASE_URL") or getattr(settings, "GRANTPILOT_LLM_BASE_URL", None)
    return bool(enabled and key and base)


def _evidence_pack(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot],
    confirmed_facts: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    return {
        "profile": profile.model_dump(),
        "opportunity": opportunity.model_dump(),
        "documents": [d.model_dump() for d in documents],
        "confirmed_facts": confirmed_facts or [],
        "rules": [
            "Only use facts present in profile, opportunity, documents, or confirmed_facts.",
            "Never invent budgets, registration numbers, partnerships, or impact metrics.",
            "Mark missing information explicitly as gaps.",
            "Cite sources_used as profile|opportunity|document for each section.",
            "Only reference confirmed_facts that include document_id and fact_value.",
        ],
    }


async def generate_proposal(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot] | None = None,
    *,
    confirmed_facts: list[dict[str, Any]] | None = None,
) -> ProposalDraft:
    documents = documents or []
    if not llm_configured():
        draft = draft_proposal(
            profile, opportunity, documents, confirmed_facts=confirmed_facts
        )
        draft.mode = "deterministic"
        return draft

    try:
        llm_draft = await _call_llm(profile, opportunity, documents, confirmed_facts)
        if llm_draft is not None:
            return llm_draft
    except Exception:
        pass

    draft = draft_proposal(
        profile, opportunity, documents, confirmed_facts=confirmed_facts
    )
    draft.mode = "deterministic_fallback"
    return draft


async def _call_llm(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot],
    confirmed_facts: list[dict[str, Any]] | None,
) -> ProposalDraft | None:
    settings = get_settings()
    api_key = os.getenv("GRANTPILOT_LLM_API_KEY") or getattr(settings, "GRANTPILOT_LLM_API_KEY", None)
    base = (
        os.getenv("GRANTPILOT_LLM_BASE_URL")
        or getattr(settings, "GRANTPILOT_LLM_BASE_URL", None)
        or ""
    ).rstrip("/")
    model = (
        os.getenv("GRANTPILOT_LLM_MODEL")
        or getattr(settings, "GRANTPILOT_LLM_MODEL", None)
        or "gpt-4o-mini"
    )

    pack = _evidence_pack(profile, opportunity, documents, confirmed_facts)
    system = (
        "You are GrantPilot proposal writer. Return ONLY valid JSON matching the schema: "
        "{title: string, sections: [{heading, body, sources_used: string[], gaps: string[]}], "
        "gaps_summary: string[]}. Never invent financial figures, registrations, or partners. "
        "Only use confirmed_facts values that appear in the evidence pack."
    )
    user = json.dumps(pack, ensure_ascii=False)[:12000]

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(f"{base}/chat/completions", headers=headers, json=payload)
        if resp.status_code >= 400:
            return None
        data = resp.json()

    content = (
        data.get("choices", [{}])[0]
        .get("message", {})
        .get("content")
        or ""
    )
    if not content.strip():
        return None
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return None

    sections_in = parsed.get("sections") or []
    sections: list[ProposalSection] = []
    for s in sections_in:
        if not isinstance(s, dict):
            continue
        heading = str(s.get("heading") or "Section")[:200]
        body = str(s.get("body") or "").strip()
        if not body:
            continue
        sources = s.get("sources_used") or ["profile", "opportunity"]
        cleaned_sources = []
        for src in sources:
            if src in ("profile", "opportunity", "document"):
                cleaned_sources.append(src)
        if not cleaned_sources:
            cleaned_sources = ["profile", "opportunity"]
        gaps = [str(g) for g in (s.get("gaps") or [])][:20]
        if re_budget_claim(body) and "budget" not in " ".join(gaps).lower():
            if not any(
                f.get("fact_key") == "financial_figure" for f in (confirmed_facts or [])
            ):
                gaps.append("budget_unverified")
                body = (
                    body
                    + " [Gap] Budget figures require founder-confirmed financial evidence."
                )
        sections.append(
            ProposalSection(
                heading=heading,
                body=body[:8000],
                sources_used=cleaned_sources,  # type: ignore[arg-type]
                gaps=gaps,
            )
        )

    if not sections:
        return None

    # Always merge deterministic evidence refs from confirmed facts
    det = draft_proposal(
        profile, opportunity, documents, confirmed_facts=confirmed_facts
    )
    gaps_summary = [str(g) for g in (parsed.get("gaps_summary") or [])][:50]
    title = str(parsed.get("title") or f"Draft: {profile.company_name} — {opportunity.title}")[:500]

    return ProposalDraft(
        opportunity_id=opportunity.id,
        title=title,
        sections=sections,
        gaps_summary=gaps_summary,
        instrument_type=(opportunity.opportunity_type or "other").lower(),
        agent="proposal_writer",
        mode="llm",
        evidence_used=det.evidence_used,
    )


def re_budget_claim(body: str) -> bool:
    import re

    return bool(
        re.search(
            r"(?i)(?:budget|cost|total)\s+(?:of\s+)?(?:USD|KES|EUR|GBP|\$)\s*[0-9]{2,}",
            body,
        )
    )


def generate_proposal_sync(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot] | None = None,
    *,
    confirmed_facts: list[dict[str, Any]] | None = None,
) -> ProposalDraft:
    """Sync path used when LLM is disabled (tests / default)."""
    documents = documents or []
    draft = draft_proposal(
        profile, opportunity, documents, confirmed_facts=confirmed_facts
    )
    draft.mode = "deterministic"
    return draft
