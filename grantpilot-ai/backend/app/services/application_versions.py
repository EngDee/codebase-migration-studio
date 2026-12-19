"""Immutable application version freeze + hash verification.

A frozen version captures opportunity/eligibility/proposal/quality snapshots,
confirmed facts, and document content hashes. Approvals bind to version_id +
package_hash only — never to mutable Application draft state.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Application,
    ApplicationVersion,
    ApplicationVersionDocument,
    ApplicationVersionFact,
    Document,
    DocumentFact,
    FundingOpportunity,
)
from app.services.package_hash import (
    build_package_payload,
    compute_package_hash,
    opportunity_snapshot,
)


def _loads(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def _next_version_number(db: AsyncSession, application_id: str) -> int:
    result = await db.execute(
        select(func.coalesce(func.max(ApplicationVersion.version_number), 0)).where(
            ApplicationVersion.application_id == application_id
        )
    )
    return int(result.scalar_one()) + 1


async def freeze_application_version(
    db: AsyncSession,
    *,
    application: Application,
    organisation_id: str,
    created_by: str | None = None,
    freeze_note: str | None = None,
    declarations: dict[str, Any] | None = None,
) -> ApplicationVersion:
    """Snapshot current package into an append-only ApplicationVersion."""
    if application.organisation_id != organisation_id:
        raise HTTPException(status_code=404, detail="Application not found")

    opp = await db.get(FundingOpportunity, application.opportunity_id)
    opp_snap = opportunity_snapshot(opp)

    eligibility = _loads(application.eligibility_json)
    proposal = _loads(application.draft_json)
    quality = _loads(application.quality_json)

    docs = list(
        (
            await db.execute(
                select(Document).where(Document.organisation_id == organisation_id)
            )
        ).scalars().all()
    )
    facts = list(
        (
            await db.execute(
                select(DocumentFact).where(
                    DocumentFact.organisation_id == organisation_id,
                    DocumentFact.status == "confirmed",
                )
            )
        ).scalars().all()
    )

    # Map document_id -> content_hash for fact evidence refs
    doc_hash = {d.id: (d.content_hash or "") for d in docs}

    doc_payload = [
        {
            "document_id": d.id,
            "content_hash": d.content_hash or "",
            "filename": d.filename,
            "role": d.category or "other",
        }
        for d in docs
    ]
    fact_payload = [
        {
            "fact_id": f.id,
            "fact_key": f.fact_key,
            "fact_value": f.fact_value,
            "document_id": f.document_id,
            "content_hash": doc_hash.get(f.document_id, ""),
            "page_ref": f.page_ref,
        }
        for f in facts
    ]

    version_number = await _next_version_number(db, application.id)
    generator = None
    if isinstance(proposal, dict):
        generator = {
            "mode": proposal.get("mode"),
            "agent": proposal.get("agent"),
            "generation_meta": proposal.get("generation_meta"),
        }

    payload = build_package_payload(
        application_id=application.id,
        organisation_id=organisation_id,
        version_number=version_number,
        opportunity=opp_snap,
        eligibility=eligibility if isinstance(eligibility, dict) else None,
        proposal=proposal if isinstance(proposal, dict) else None,
        quality=quality if isinstance(quality, dict) else None,
        budget=None,
        declarations=declarations or {},
        facts=fact_payload,
        documents=doc_payload,
        generator=generator,
    )
    package_hash = compute_package_hash(payload)

    now = datetime.now(timezone.utc)
    version = ApplicationVersion(
        organisation_id=organisation_id,
        application_id=application.id,
        version_number=version_number,
        status="frozen",
        package_hash=package_hash,
        opportunity_snapshot_json=json.dumps(opp_snap, ensure_ascii=False),
        eligibility_snapshot_json=application.eligibility_json,
        proposal_snapshot_json=application.draft_json,
        quality_snapshot_json=application.quality_json,
        budget_snapshot_json=None,
        declarations_json=json.dumps(declarations or {}, ensure_ascii=False),
        generator_meta_json=json.dumps(generator or {}, ensure_ascii=False),
        freeze_note=(freeze_note or "")[:500] or None,
        created_by=created_by,
        frozen_at=now,
    )
    db.add(version)
    await db.flush()

    for d in docs:
        db.add(
            ApplicationVersionDocument(
                organisation_id=organisation_id,
                version_id=version.id,
                document_id=d.id,
                content_hash=d.content_hash or "",
                filename=d.filename,
                role=d.category or "other",
            )
        )
    for f in facts:
        db.add(
            ApplicationVersionFact(
                organisation_id=organisation_id,
                version_id=version.id,
                document_fact_id=f.id,
                document_id=f.document_id,
                fact_key=f.fact_key,
                fact_value=f.fact_value,
                content_hash=doc_hash.get(f.document_id, ""),
                page_ref=f.page_ref,
                excerpt=f.excerpt,
            )
        )
    await db.flush()
    return version


async def list_versions(
    db: AsyncSession,
    *,
    application_id: str,
    organisation_id: str,
) -> list[ApplicationVersion]:
    result = await db.execute(
        select(ApplicationVersion)
        .where(
            ApplicationVersion.application_id == application_id,
            ApplicationVersion.organisation_id == organisation_id,
        )
        .order_by(ApplicationVersion.version_number.desc())
    )
    return list(result.scalars().all())


async def get_version(
    db: AsyncSession,
    *,
    version_id: str,
    organisation_id: str,
) -> ApplicationVersion:
    version = await db.get(ApplicationVersion, version_id)
    if not version or version.organisation_id != organisation_id:
        raise HTTPException(status_code=404, detail="Application version not found")
    return version


async def verify_version_hash(
    db: AsyncSession,
    *,
    version_id: str,
    organisation_id: str,
) -> dict[str, Any]:
    """Recompute package hash from frozen snapshots and compare to stored value."""
    version = await get_version(db, version_id=version_id, organisation_id=organisation_id)

    docs = list(
        (
            await db.execute(
                select(ApplicationVersionDocument).where(
                    ApplicationVersionDocument.version_id == version.id,
                    ApplicationVersionDocument.organisation_id == organisation_id,
                )
            )
        ).scalars().all()
    )
    facts = list(
        (
            await db.execute(
                select(ApplicationVersionFact).where(
                    ApplicationVersionFact.version_id == version.id,
                    ApplicationVersionFact.organisation_id == organisation_id,
                )
            )
        ).scalars().all()
    )

    opp = _loads(version.opportunity_snapshot_json) or {}
    eligibility = _loads(version.eligibility_snapshot_json)
    proposal = _loads(version.proposal_snapshot_json)
    quality = _loads(version.quality_snapshot_json)
    declarations = _loads(version.declarations_json) or {}
    generator = _loads(version.generator_meta_json) or {}

    payload = build_package_payload(
        application_id=version.application_id,
        organisation_id=organisation_id,
        version_number=version.version_number,
        opportunity=opp if isinstance(opp, dict) else {},
        eligibility=eligibility if isinstance(eligibility, dict) else None,
        proposal=proposal if isinstance(proposal, dict) else None,
        quality=quality if isinstance(quality, dict) else None,
        budget=_loads(version.budget_snapshot_json),
        declarations=declarations if isinstance(declarations, dict) else {},
        facts=[
            {
                "fact_id": f.document_fact_id or f.id,
                "fact_key": f.fact_key,
                "fact_value": f.fact_value,
                "document_id": f.document_id,
                "content_hash": f.content_hash,
                "page_ref": f.page_ref,
            }
            for f in facts
        ],
        documents=[
            {
                "document_id": d.document_id,
                "content_hash": d.content_hash,
                "filename": d.filename,
                "role": d.role,
            }
            for d in docs
        ],
        generator=generator if isinstance(generator, dict) else {},
    )
    recomputed = compute_package_hash(payload)
    return {
        "version_id": version.id,
        "version_number": version.version_number,
        "stored_package_hash": version.package_hash,
        "recomputed_package_hash": recomputed,
        "matches": recomputed == version.package_hash,
    }
