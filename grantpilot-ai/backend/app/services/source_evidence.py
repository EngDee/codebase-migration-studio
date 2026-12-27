"""S1-04/S1-05 immutable source evidence service.

Invariant: never UPDATE an existing SourceEvidence row's content fields.
New retrieval or verification always inserts a new version and may mark the
prior head as superseded via a *new* row's supersedes_id (and optionally a
status flip only through a dedicated supersede path that still preserves
the old decision payload).

S1-05: discovery retrieval records pending evidence; HTTP 200 is not verification.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models_source_evidence import SourceEvidence

EXTRACTOR_VERSION = "s1-05-v1"
MAX_CAPTURE_CHARS = 64_000


def content_hash_of(payload: str | bytes) -> str:
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _truncate_capture(text: str | None) -> str | None:
    if text is None:
        return None
    if len(text) <= MAX_CAPTURE_CHARS:
        return text
    return text[:MAX_CAPTURE_CHARS] + "\n/* truncated */"


async def _next_version_number(db: AsyncSession, opportunity_id: str) -> int:
    result = await db.execute(
        select(func.coalesce(func.max(SourceEvidence.version_number), 0)).where(
            SourceEvidence.opportunity_id == opportunity_id
        )
    )
    return int(result.scalar_one()) + 1


async def latest_evidence(
    db: AsyncSession, opportunity_id: str
) -> SourceEvidence | None:
    result = await db.execute(
        select(SourceEvidence)
        .where(SourceEvidence.opportunity_id == opportunity_id)
        .order_by(SourceEvidence.version_number.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def record_retrieval(
    db: AsyncSession,
    *,
    opportunity_id: str,
    source_url: str,
    captured_representation: str | None = None,
    evidence_spans: list[dict[str, Any]] | None = None,
    content_hash: str | None = None,
    retrieved_at: datetime | None = None,
    extractor_version: str = EXTRACTOR_VERSION,
) -> SourceEvidence:
    """Append a retrieval evidence version. Does not verify.

    HTTP success of a fetch must call this; verification is a separate decision.
    """
    url = (source_url or "").strip()
    if not url:
        raise ValueError("source_url is required for source evidence")

    capture = _truncate_capture(captured_representation)
    if content_hash is None and capture is not None:
        content_hash = content_hash_of(capture)

    prior = await latest_evidence(db, opportunity_id)
    version = await _next_version_number(db, opportunity_id)
    now = retrieved_at or datetime.now(timezone.utc)

    row = SourceEvidence(
        opportunity_id=opportunity_id,
        version_number=version,
        supersedes_id=prior.id if prior else None,
        source_url=url,
        retrieved_at=now,
        content_hash=content_hash,
        captured_representation=capture,
        evidence_spans_json=json.dumps(evidence_spans) if evidence_spans else None,
        extractor_version=extractor_version,
        verification_decision="pending",
        effective_from=now,
    )
    db.add(row)
    await db.flush()
    return row


async def record_retrieval_if_changed(
    db: AsyncSession,
    *,
    opportunity_id: str,
    source_url: str,
    captured_representation: str | None = None,
    evidence_spans: list[dict[str, Any]] | None = None,
    content_hash: str | None = None,
    retrieved_at: datetime | None = None,
    extractor_version: str = EXTRACTOR_VERSION,
) -> tuple[SourceEvidence, bool]:
    """Append retrieval only when URL or content hash differs from the head.

    Returns (row, created). Idempotent rescans with the same capture do not
    invent extra pending versions; changed content always appends.
    Never mutates a prior row.
    """
    url = (source_url or "").strip()
    if not url:
        raise ValueError("source_url is required for source evidence")

    capture = _truncate_capture(captured_representation)
    hash_val = content_hash
    if hash_val is None and capture is not None:
        hash_val = content_hash_of(capture)

    prior = await latest_evidence(db, opportunity_id)
    if (
        prior is not None
        and prior.source_url == url
        and prior.content_hash is not None
        and hash_val is not None
        and prior.content_hash == hash_val
    ):
        return prior, False

    row = await record_retrieval(
        db,
        opportunity_id=opportunity_id,
        source_url=url,
        captured_representation=capture,
        evidence_spans=evidence_spans,
        content_hash=hash_val,
        retrieved_at=retrieved_at,
        extractor_version=extractor_version,
    )
    return row, True


async def record_verification_decision(
    db: AsyncSession,
    *,
    opportunity_id: str,
    source_url: str,
    decision: str,
    actor_user_id: str,
    notes: str | None = None,
    checklist: dict[str, Any] | None = None,
    content_hash: str | None = None,
    captured_representation: str | None = None,
    base_evidence_id: str | None = None,
) -> SourceEvidence:
    """Append a verification decision as a new evidence version.

    Never mutates a prior SourceEvidence row. Optionally chains from the
    latest retrieval or an explicit base_evidence_id.
    """
    if decision not in ("verified", "rejected", "needs_evidence"):
        raise ValueError("decision must be verified, rejected, or needs_evidence")

    url = (source_url or "").strip()
    if not url:
        raise ValueError("Cannot record verification without source_url")

    prior: SourceEvidence | None = None
    if base_evidence_id:
        prior = await db.get(SourceEvidence, base_evidence_id)
        if prior is None or prior.opportunity_id != opportunity_id:
            raise ValueError("base_evidence_id does not belong to this opportunity")
    else:
        prior = await latest_evidence(db, opportunity_id)

    # Carry forward capture/hash from prior retrieval when not re-supplied.
    capture = _truncate_capture(captured_representation)
    if capture is None and prior is not None:
        capture = prior.captured_representation
    hash_val = content_hash
    if hash_val is None and prior is not None:
        hash_val = prior.content_hash
    if hash_val is None and capture is not None:
        hash_val = content_hash_of(capture)

    version = await _next_version_number(db, opportunity_id)
    now = datetime.now(timezone.utc)

    row = SourceEvidence(
        opportunity_id=opportunity_id,
        version_number=version,
        supersedes_id=prior.id if prior else None,
        source_url=url,
        retrieved_at=prior.retrieved_at if prior else now,
        content_hash=hash_val,
        captured_representation=capture,
        evidence_spans_json=prior.evidence_spans_json if prior else None,
        extractor_version=prior.extractor_version if prior else EXTRACTOR_VERSION,
        verification_decision=decision,
        verified_by=actor_user_id,
        verified_at=now,
        verification_notes=notes,
        checklist_json=json.dumps(checklist) if checklist else None,
        effective_from=now,
    )
    db.add(row)
    await db.flush()
    return row


async def list_evidence_history(
    db: AsyncSession, opportunity_id: str
) -> list[SourceEvidence]:
    result = await db.execute(
        select(SourceEvidence)
        .where(SourceEvidence.opportunity_id == opportunity_id)
        .order_by(SourceEvidence.version_number.asc())
    )
    return list(result.scalars().all())
