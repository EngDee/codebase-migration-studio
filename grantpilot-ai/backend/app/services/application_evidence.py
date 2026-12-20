"""Application-scoped document and confirmed-fact selection (Stage 2A R3).

Proposals and freezes must use application_documents associations — never the
full organisation document inventory by default.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApplicationDocument, Document, DocumentFact
from app.services.evidence_fingerprint import (
    EvidenceFingerprintError,
    compute_evidence_fingerprint,
)


async def list_application_documents(
    db: AsyncSession, *,
    application_id: str,
    organisation_id: str,
) -> list[Document]:
    assoc_ids = list(
        (
            await db.execute(
                select(ApplicationDocument.document_id).where(
                    ApplicationDocument.application_id == application_id,
                    ApplicationDocument.organisation_id == organisation_id,
                )
            )
        ).scalars().all()
    )
    if not assoc_ids:
        return []
    docs = list(
        (
            await db.execute(
                select(Document).where(
                    Document.organisation_id == organisation_id,
                    Document.id.in_(assoc_ids),
                )
            )
        ).scalars().all()
    )
    return docs


async def confirmed_facts_for_documents(
    db: AsyncSession, *,
    organisation_id: str,
    document_ids: list[str],
) -> list[dict]:
    if not document_ids:
        return []
    facts_result = await db.execute(
        select(DocumentFact).where(
            DocumentFact.organisation_id == organisation_id,
            DocumentFact.status == "confirmed",
            DocumentFact.document_id.in_(document_ids),
        )
    )
    return [
        {
            "id": f.id,
            "fact_id": f.id,
            "evidence_id": f.id,
            "fact_key": f.fact_key,
            "fact_value": f.fact_value,
            "page_ref": f.page_ref,
            "page_ref_approximate": bool(
                f.page_ref and str(f.page_ref).startswith("approx_")
            ),
            "excerpt": f.excerpt,
            "document_id": f.document_id,
            "confirmed_by": f.confirmed_by,
            "status": f.status,
            "extractor_version": f.extractor_version,
        }
        for f in facts_result.scalars().all()
    ]


def documents_to_fingerprint_rows(docs: list[Document]) -> list[dict[str, Any]]:
    """Canonical document rows for fingerprinting (fail-closed on missing hash)."""
    rows: list[dict[str, Any]] = []
    for d in docs:
        rows.append(
            {
                "id": d.id,
                "document_id": d.id,
                "content_hash": d.content_hash,
                "filename": d.filename,
                "category": d.category or "other",
            }
        )
    return rows


async def load_evidence_for_fingerprint(
    db: AsyncSession, *,
    application_id: str,
    organisation_id: str,
) -> tuple[list[Document], list[dict], str]:
    """Load associated docs + confirmed facts and compute canonical fingerprint.

    Raises HTTPException 400 on empty selection or invalid/missing hashes.
    """
    docs = await list_application_documents(
        db, application_id=application_id, organisation_id=organisation_id
    )
    if not docs:
        raise HTTPException(
            status_code=400,
            detail=(
                "No documents selected for this application. "
                "Associate evidence via PUT /applications/{id}/documents first."
            ),
        )
    doc_ids = [d.id for d in docs]
    facts = await confirmed_facts_for_documents(
        db, organisation_id=organisation_id, document_ids=doc_ids
    )
    try:
        fp = compute_evidence_fingerprint(
            documents=documents_to_fingerprint_rows(docs),
            facts=facts,
        )
    except EvidenceFingerprintError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return docs, facts, fp


async def set_application_documents(
    db: AsyncSession, *,
    application_id: str,
    organisation_id: str,
    document_ids: list[str],
) -> list[str]:
    """Replace application evidence associations with the given org-owned docs."""
    requested = list(dict.fromkeys([d for d in document_ids if d]))
    if requested:
        found = list(
            (
                await db.execute(
                    select(Document.id).where(
                        Document.organisation_id == organisation_id,
                        Document.id.in_(requested),
                    )
                )
            ).scalars().all()
        )
        found_set = set(found)
        missing = [d for d in requested if d not in found_set]
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"Document(s) not accessible in this organisation: {missing[0]}",
            )

    existing = list(
        (
            await db.execute(
                select(ApplicationDocument).where(
                    ApplicationDocument.application_id == application_id,
                    ApplicationDocument.organisation_id == organisation_id,
                )
            )
        ).scalars().all()
    )
    for row in existing:
        await db.delete(row)
    await db.flush()

    for doc_id in requested:
        doc = await db.get(Document, doc_id)
        db.add(
            ApplicationDocument(
                organisation_id=organisation_id,
                application_id=application_id,
                document_id=doc_id,
                role=(doc.category if doc else None) or "other",
            )
        )
    await db.flush()
    return requested
