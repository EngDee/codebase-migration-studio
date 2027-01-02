"""Evidence-reference integrity — resolve and validate document facts."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import EvidenceRef
from app.models import Document, DocumentFact


async def load_confirmed_facts_for_org(
    db: AsyncSession, organisation_id: str
) -> list[DocumentFact]:
    result = await db.execute(
        select(DocumentFact).where(
            DocumentFact.organisation_id == organisation_id,
            DocumentFact.status == "confirmed",
        )
    )
    return list(result.scalars().all())


async def validate_evidence_refs(
    db: AsyncSession,
    organisation_id: str,
    refs: list[EvidenceRef] | list[dict[str, Any]],
) -> list[EvidenceRef]:
    """Return only refs that resolve to confirmed DocumentFact rows for this org.

    Rejects: missing ids, wrong org, pending/rejected, mismatched document_id,
    deleted documents, and client-supplied fabricated evidence ids.
    """
    if not refs:
        return []

    normalised: list[dict[str, Any]] = []
    for r in refs:
        if isinstance(r, EvidenceRef):
            normalised.append(r.model_dump())
        elif isinstance(r, dict):
            normalised.append(r)

    evidence_ids = {
        str(r.get("evidence_id") or r.get("id") or r.get("fact_id") or "").strip()
        for r in normalised
        if (r.get("kind") or "document_fact") == "document_fact"
    }
    evidence_ids.discard("")
    if not evidence_ids:
        return []

    facts_result = await db.execute(
        select(DocumentFact).where(
            DocumentFact.id.in_(list(evidence_ids)),
            DocumentFact.organisation_id == organisation_id,
            DocumentFact.status == "confirmed",
        )
    )
    facts_by_id = {f.id: f for f in facts_result.scalars().all()}

    doc_ids = {f.document_id for f in facts_by_id.values()}
    docs_by_id: dict[str, Document] = {}
    if doc_ids:
        docs_result = await db.execute(
            select(Document).where(
                Document.id.in_(list(doc_ids)),
                Document.organisation_id == organisation_id,
            )
        )
        docs_by_id = {d.id: d for d in docs_result.scalars().all()}

    valid: list[EvidenceRef] = []
    for r in normalised:
        if (r.get("kind") or "document_fact") != "document_fact":
            continue
        eid = str(r.get("evidence_id") or r.get("id") or r.get("fact_id") or "").strip()
        if not eid or eid not in facts_by_id:
            continue
        fact = facts_by_id[eid]
        if fact.document_id not in docs_by_id:
            continue
        claimed_doc = r.get("document_id")
        if claimed_doc and str(claimed_doc) != fact.document_id:
            continue
        valid.append(
            EvidenceRef(
                kind="document_fact",
                evidence_id=fact.id,
                document_id=fact.document_id,
                fact_key=fact.fact_key,
                fact_value=fact.fact_value,
                page_ref=fact.page_ref,
                page_ref_approximate=bool(
                    fact.page_ref and str(fact.page_ref).startswith("approx_")
                ),
                excerpt=(fact.excerpt[:400] if fact.excerpt else None),
                confirmed_by=fact.confirmed_by,
            )
        )
    return valid


def filter_section_evidence_after_edit(
    previous_evidence: list[dict[str, Any]] | None,
    new_body: str,
    *,
    body_unchanged: bool,
) -> list[dict[str, Any]]:
    """Preserve section evidence on save; drop refs no longer supported by body text."""
    prev = previous_evidence or []
    if body_unchanged:
        return [e for e in prev if isinstance(e, dict)]
    kept: list[dict[str, Any]] = []
    for e in prev:
        if not isinstance(e, dict):
            continue
        val = (e.get("fact_value") or "").strip()
        if val and val in new_body:
            kept.append(e)
    return kept
