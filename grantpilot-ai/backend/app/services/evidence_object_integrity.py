"""R3 — Underlying evidence-object integrity (distinct from package-manifest hash).

Retrieves stored object bytes and compares SHA-256 to the frozen content_hash.
Missing, substituted, or corrupted objects fail verification.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage as storage_service
from app.models import ApplicationVersionDocument, Document
from app.services.package_hash import content_hash_bytes


async def verify_evidence_objects(
    db: AsyncSession,
    *,
    version_id: str,
    organisation_id: str,
) -> dict[str, Any]:
    """Compare actual storage bytes to each frozen ApplicationVersionDocument.content_hash."""
    rows = list(
        (
            await db.execute(
                select(ApplicationVersionDocument).where(
                    ApplicationVersionDocument.version_id == version_id,
                    ApplicationVersionDocument.organisation_id == organisation_id,
                )
            )
        ).scalars().all()
    )
    results: list[dict[str, Any]] = []
    all_ok = True
    for row in rows:
        doc = await db.get(Document, row.document_id)
        entry: dict[str, Any] = {
            "document_id": row.document_id,
            "frozen_content_hash": row.content_hash,
            "filename": row.filename,
        }
        if not doc or doc.organisation_id != organisation_id:
            entry["status"] = "missing_document_row"
            entry["matches"] = False
            all_ok = False
            results.append(entry)
            continue
        try:
            data = storage_service.get_backend().get_bytes(organisation_id, doc.storage_key)
        except HTTPException:
            entry["status"] = "missing_object"
            entry["matches"] = False
            all_ok = False
            results.append(entry)
            continue
        actual = content_hash_bytes(data)
        entry["actual_content_hash"] = actual
        entry["matches"] = actual == (row.content_hash or "")
        entry["status"] = "ok" if entry["matches"] else "hash_mismatch"
        if not entry["matches"]:
            all_ok = False
        results.append(entry)

    return {
        "version_id": version_id,
        "integrity_scope": "evidence_object_bytes",
        "all_match": all_ok,
        "documents": results,
    }
