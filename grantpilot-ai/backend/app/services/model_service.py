"""Dedicated model service boundary for proposal generation.

Default path is the deterministic gap-honest template engine.
Optional LLM path is only used when GRANTPILOT_LLM_ENABLED=true and an API
key/base URL are configured. Confirmed facts are used on BOTH paths.

Observability: generation_meta records provider host, model, latency, token
usage and fallback_reason. Never log API keys, tokens, or document bodies.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.agents.proposal import draft_proposal
from app.agents.schemas import (
    DocumentSnapshot,
    GenerationMeta,
    OpportunitySnapshot,
    ProfileSnapshot,
    ProposalDraft,
    ProposalSection,
)
from app.config import get_settings

logger = logging.getLogger("grantpilot.model_service")

# Rough public pricing for estimate only (USD per 1M tokens). Not billed truth.
_COST_PER_1M = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "default": (1.00, 3.00),
}


def llm_configured() -> bool:
    settings = get_settings()
    enabled = (os.getenv("GRANTPILOT_LLM_ENABLED") or "").lower() in ("1", "true", "yes")
    if not enabled:
        enabled = bool(getattr(settings, "GRANTPILOT_LLM_ENABLED", False))
    key = os.getenv("GRANTPILOT_LLM_API_KEY") or getattr(settings, "GRANTPILOT_LLM_API_KEY", None)
    base = os.getenv("GRANTPILOT_LLM_BASE_URL") or getattr(settings, "GRANTPILOT_LLM_BASE_URL", None)
    return bool(enabled and key and base)


def _provider_host(base_url: str) -> str | None:
    try:
        host = urlparse(base_url).hostname
        return host
    except Exception:
        return None


def _estimate_cost(model: str, prompt_tokens: int | None, completion_tokens: int | None) -> float | None:
    if prompt_tokens is None and completion_tokens is None:
        return None
    rates = _COST_PER_1M.get(model) or _COST_PER_1M["default"]
    pt = prompt_tokens or 0
    ct = completion_tokens or 0
    return round((pt * rates[0] + ct * rates[1]) / 1_000_000, 6)


def _evidence_pack(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot],
    confirmed_facts: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    # Only pass structured confirmed facts — never raw document bytes
    safe_facts = []
    for f in confirmed_facts or []:
        if not isinstance(f, dict):
            continue
        if not f.get("fact_value"):
            continue
        safe_facts.append(
            {
                "id": f.get("id") or f.get("fact_id") or f.get("evidence_id"),
                "document_id": f.get("document_id"),
                "fact_key": f.get("fact_key"),
                "fact_value": str(f.get("fact_value"))[:500],
                "page_ref": f.get("page_ref"),
            }
        )
    return {
        "profile": profile.model_dump(),
        "opportunity": opportunity.model_dump(),
        "documents": [d.model_dump() for d in documents],
        "confirmed_facts": safe_facts,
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
        draft.generation_meta = GenerationMeta(fallback_reason=None)
        return draft

    try:
        llm_draft, meta = await _call_llm(profile, opportunity, documents, confirmed_facts)
        if llm_draft is not None:
            llm_draft.generation_meta = meta
            return llm_draft
        fallback_reason = (meta.fallback_reason if meta else None) or "llm_returned_empty"
    except Exception as exc:
        # Never log exception args that might contain response bodies with secrets
        fallback_reason = f"llm_exception:{type(exc).__name__}"
        logger.warning(
            "llm_proposal_failed reason=%s", fallback_reason
        )
        meta = GenerationMeta(fallback_reason=fallback_reason)

    draft = draft_proposal(
        profile, opportunity, documents, confirmed_facts=confirmed_facts
    )
    draft.mode = "deterministic_fallback"
    draft.generation_meta = meta if isinstance(meta, GenerationMeta) else GenerationMeta(
        fallback_reason=fallback_reason
    )
    logger.info(
        "proposal_fallback mode=deterministic_fallback reason=%s",
        draft.generation_meta.fallback_reason,
    )
    return draft


async def _call_llm(
    profile: ProfileSnapshot,
    opportunity: OpportunitySnapshot,
    documents: list[DocumentSnapshot],
    confirmed_facts: list[dict[str, Any]] | None,
) -> tuple[ProposalDraft | None, GenerationMeta]:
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
    timeout_s = float(os.getenv("GRANTPILOT_LLM_TIMEOUT_SECONDS") or "30")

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

    meta = GenerationMeta(
        provider_host=_provider_host(base),
        model=model,
    )
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.post(
                f"{base}/chat/completions", headers=headers, json=payload
            )
    except httpx.TimeoutException:
        meta.fallback_reason = "timeout"
        meta.latency_ms = int((time.perf_counter() - started) * 1000)
        logger.warning(
            "llm_timeout host=%s model=%s latency_ms=%s",
            meta.provider_host,
            model,
            meta.latency_ms,
        )
        return None, meta
    except httpx.HTTPError as exc:
        meta.fallback_reason = f"http_error:{type(exc).__name__}"
        meta.latency_ms = int((time.perf_counter() - started) * 1000)
        logger.warning(
            "llm_http_error host=%s model=%s reason=%s",
            meta.provider_host,
            model,
            meta.fallback_reason,
        )
        return None, meta

    meta.latency_ms = int((time.perf_counter() - started) * 1000)
    meta.http_status = resp.status_code

    if resp.status_code == 429:
        meta.fallback_reason = "rate_limited"
        logger.warning(
            "llm_rate_limited host=%s model=%s latency_ms=%s",
            meta.provider_host,
            model,
            meta.latency_ms,
        )
        return None, meta
    if resp.status_code >= 500:
        meta.fallback_reason = f"provider_outage:{resp.status_code}"
        logger.warning(
            "llm_provider_outage host=%s status=%s latency_ms=%s",
            meta.provider_host,
            resp.status_code,
            meta.latency_ms,
        )
        return None, meta
    if resp.status_code >= 400:
        meta.fallback_reason = f"http_status:{resp.status_code}"
        return None, meta

    try:
        data = resp.json()
    except Exception:
        meta.fallback_reason = "malformed_json_envelope"
        return None, meta

    usage = data.get("usage") or {}
    meta.prompt_tokens = usage.get("prompt_tokens")
    meta.completion_tokens = usage.get("completion_tokens")
    meta.total_tokens = usage.get("total_tokens")
    meta.estimated_cost_usd = _estimate_cost(
        model, meta.prompt_tokens, meta.completion_tokens
    )

    content = (
        data.get("choices", [{}])[0]
        .get("message", {})
        .get("content")
        or ""
    )
    if not content.strip():
        meta.fallback_reason = "empty_content"
        return None, meta
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        meta.fallback_reason = "malformed_response"
        return None, meta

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
        meta.fallback_reason = "no_valid_sections"
        return None, meta

    # Always merge deterministic evidence refs from confirmed facts
    det = draft_proposal(
        profile, opportunity, documents, confirmed_facts=confirmed_facts
    )
    gaps_summary = [str(g) for g in (parsed.get("gaps_summary") or [])][:50]
    title = str(parsed.get("title") or f"Draft: {profile.company_name} — {opportunity.title}")[:500]

    logger.info(
        "llm_proposal_ok host=%s model=%s latency_ms=%s tokens=%s",
        meta.provider_host,
        model,
        meta.latency_ms,
        meta.total_tokens,
    )

    return (
        ProposalDraft(
            opportunity_id=opportunity.id,
            title=title,
            sections=sections,
            gaps_summary=gaps_summary,
            instrument_type=(opportunity.opportunity_type or "other").lower(),
            agent="proposal_writer",
            mode="llm",
            evidence_used=det.evidence_used,
            generation_meta=meta,
        ),
        meta,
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
    draft.generation_meta = GenerationMeta()
    return draft
