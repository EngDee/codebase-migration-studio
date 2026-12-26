"""Shared lock-aware evidence operations for application routes (Stage 2A)."""
from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Application,
    ApplicationVersionDocument,
    ApplicationVersionFact,
    ApprovalToken,
)
from app.services.application_evidence import load_evidence_for_fingerprint
from app.services.application_versions import get_version, lock_application, verify_version_hash
from app.services.evidence_fingerprint import fingerprint_from_draft
from app.services.evidence_object_integrity import verify_evidence_objects


def assert_draft_editable(app: Application) -> None:
    if app.status not in ("draft", "eligibility", "discovered"):
        raise HTTPException(
            status_code=400,
            detail="Draft is not editable in current status",
        )


def assert_evidence_mutable(app: Application) -> None:
    if app.status in ("pending_approval", "approved", "submitted"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot change application evidence while status is {app.status}; "
                "reject the pending approval or return to draft first"
            ),
        )


async def lock_and_load_fingerprint(
    db: AsyncSession, *,
    application_id: str,
    organisation_id: str,
) -> tuple[Application, list, list[dict], str]:
    """Lock application row, then load evidence + fingerprint in the same transaction."""
    app = await lock_application(db, application_id, organisation_id)
    docs, facts, fp = await load_evidence_for_fingerprint(
        db, application_id=application_id, organisation_id=organisation_id
    )
    return app, docs, facts, fp


async def require_draft_fingerprint_match(
    app: Application, current_fp: str
) -> None:
    draft_obj = None
    if app.draft_json:
        try:
            draft_obj = json.loads(app.draft_json)
        except json.JSONDecodeError:
            draft_obj = None
    draft_fp = fingerprint_from_draft(draft_obj if isinstance(draft_obj, dict) else None)
    if not draft_fp:
        raise HTTPException(
            status_code=400,
            detail="No draft bound to current evidence — run draft generation before freeze",
        )
    if draft_fp != current_fp:
        raise HTTPException(
            status_code=400,
            detail=(
                "Evidence selection fingerprint does not match the draft. "
                "Re-run draft generation after changing application documents."
            ),
        )


async def build_immutable_approval_preview(
    db: AsyncSession, *,
    application_id: str,
    organisation_id: str,
    app: Application,
    safe_http_url,
) -> dict[str, Any]:
    """Build approval preview from frozen version when a pending token exists.

    S2A-FI-02: recompute package manifest hash and verify evidence object bytes
    before presenting the frozen package. Reject tampered/missing evidence.
    """
    pending_tokens = list(
        (
            await db.execute(
                select(ApprovalToken).where(
                    ApprovalToken.application_id == application_id,
                    ApprovalToken.organisation_id == organisation_id,
                    ApprovalToken.status == "pending",
                )
            )
        ).scalars().all()
    )

    warnings: list[str] = []
    frozen_block: dict[str, Any] | None = None
    integrity: dict[str, Any] | None = None

    if pending_tokens:
        token = pending_tokens[0]
        if not token.application_version_id or not token.package_hash:
            raise HTTPException(
                status_code=400,
                detail="Pending approval is not bound to a frozen version",
            )
        version = await get_version(
            db, version_id=token.application_version_id, organisation_id=organisation_id
        )
        if version.application_id != application_id:
            raise HTTPException(
                status_code=400,
                detail="Pending approval version does not belong to this application",
            )
        if version.package_hash.lower() != token.package_hash.lower():
            raise HTTPException(
                status_code=400,
                detail="Pending approval package_hash does not match frozen version",
            )

        # Recompute frozen manifest hash before constructing preview
        manifest = await verify_version_hash(
            db, version_id=version.id, organisation_id=organisation_id
        )
        if not manifest.get("matches"):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Frozen package manifest hash verification failed; "
                    "preview refused — re-freeze required"
                ),
            )

        objects = await verify_evidence_objects(
            db, version_id=version.id, organisation_id=organisation_id
        )
        if not objects.get("all_match", False):
            bad = [
                d
                for d in (objects.get("documents") or [])
                if not d.get("matches")
            ]
            detail_parts = [
                f"{d.get('filename') or d.get('document_id')}:{d.get('status')}"
                for d in bad
            ] or ["unknown mismatch"]
            raise HTTPException(
                status_code=400,
                detail=(
                    "Evidence object integrity failed during preview; "
                    + "; ".join(detail_parts)
                ),
            )

        integrity = {
            "manifest_matches": True,
            "objects_match": True,
            "stored_package_hash": version.package_hash,
            "recomputed_package_hash": manifest.get("recomputed_package_hash"),
            "integrity_status": "ok",
        }

        def _loads(raw: str | None) -> Any:
            if not raw:
                return None
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return None

        frozen_docs = list(
            (
                await db.execute(
                    select(ApplicationVersionDocument).where(
                        ApplicationVersionDocument.version_id == version.id,
                        ApplicationVersionDocument.organisation_id == organisation_id,
                    )
                )
            ).scalars().all()
        )
        frozen_facts = list(
            (
                await db.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version.id,
                        ApplicationVersionFact.organisation_id == organisation_id,
                    )
                )
            ).scalars().all()
        )

        opp_snap = _loads(version.opportunity_snapshot_json) or {}
        if isinstance(opp_snap, dict):
            if "source_url" in opp_snap:
                opp_snap["source_url"] = safe_http_url(opp_snap.get("source_url"))
            if "application_url" in opp_snap:
                opp_snap["application_url"] = safe_http_url(opp_snap.get("application_url"))

        frozen_block = {
            "application_version_id": version.id,
            "version_number": version.version_number,
            "package_hash": version.package_hash,
            "opportunity": opp_snap,
            "eligibility": _loads(version.eligibility_snapshot_json),
            "draft": _loads(version.proposal_snapshot_json),
            "quality": _loads(version.quality_snapshot_json),
            "documents": [
                {
                    "id": d.document_id,
                    "document_id": d.document_id,
                    "filename": d.filename,
                    "category": d.role,
                    "content_hash": d.content_hash,
                }
                for d in frozen_docs
            ],
            "facts": [
                {
                    "id": f.document_fact_id,
                    "document_fact_id": f.document_fact_id,
                    "document_id": f.document_id,
                    "fact_key": f.fact_key,
                    "fact_value": f.fact_value,
                    "page_ref": f.page_ref,
                    "content_hash": f.content_hash,
                }
                for f in frozen_facts
            ],
        }
    else:
        warnings.append("No pending approval — preview reflects mutable application state")

    return {
        "application_id": app.id,
        "status": app.status,
        "frozen": frozen_block,
        "integrity": integrity,
        "warnings": warnings,
        "pending_approvals": [
            {
                "token": t.token,
                "action": t.action,
                "expires_at": t.expires_at.isoformat() if t.expires_at else None,
                "application_version_id": t.application_version_id,
                "package_hash": t.package_hash,
            }
            for t in pending_tokens
        ],
        "action_being_approved": pending_tokens[0].action if pending_tokens else "external_submit",
        "mutable_status_note": (
            "Mutable application fields are omitted while a pending approval is active; "
            "use frozen.* for the package under review."
            if frozen_block
            else None
        ),
    }
