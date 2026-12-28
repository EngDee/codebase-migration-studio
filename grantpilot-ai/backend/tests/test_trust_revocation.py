"""A1 residual: trust revocation invalidates pending approvals."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException

from app.config import get_settings, reload_settings
from app.db import Base, SessionLocal, engine, init_db
from app.models import (
    Application,
    ApplicationDocument,
    ApplicationVersion,
    ApplicationVersionDocument,
    ApprovalToken,
    Document,
    FundingOpportunity,
    Organisation,
)
from app.services.trust_revocation import revoke_document_trust
from app.services.upload_scan import SCAN_AVAILABLE, SCAN_PENDING, require_document_available
from app import storage as storage_service


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("GRANTPILOT_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "test-jwt-secret-not-for-production-use-xx")
    monkeypatch.setenv(
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "test-settings-encryption-key-32b!!"
    )
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.setenv("GRANTPILOT_STORAGE_ROOT", str(tmp_path / "store"))
    reload_settings()
    storage_service.get_backend.cache_clear()
    yield
    storage_service.get_backend.cache_clear()
    get_settings.cache_clear()


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed(db, *, app_status="pending_approval", token_status="pending"):
    org = Organisation(id=str(uuid.uuid4()), name="Trust Org")
    db.add(org)
    await db.flush()
    opp = FundingOpportunity(
        id=str(uuid.uuid4()),
        title="Grant",
        opportunity_type="grant",
        verification_status="verified",
        status="active",
        record_type="open_call",
    )
    db.add(opp)
    await db.flush()
    data = b"evidence-bytes"
    ch = hashlib.sha256(data).hexdigest()
    sk = f"{org.id}/ev.bin"
    storage_service.get_backend().put_bytes(org.id, sk, data, "application/octet-stream")
    doc = Document(
        id=str(uuid.uuid4()),
        organisation_id=org.id,
        filename="ev.bin",
        category="other",
        size_bytes=len(data),
        storage_key=sk,
        content_hash=ch,
        scan_status=SCAN_AVAILABLE,
        scan_result="clean",
        scan_content_hash=ch,
        scanned_at=datetime.now(timezone.utc),
    )
    db.add(doc)
    app = Application(
        id=str(uuid.uuid4()),
        organisation_id=org.id,
        opportunity_id=opp.id,
        status=app_status,
    )
    db.add(app)
    await db.flush()
    db.add(
        ApplicationDocument(
            organisation_id=org.id,
            application_id=app.id,
            document_id=doc.id,
            role="evidence",
        )
    )
    ver = ApplicationVersion(
        id=str(uuid.uuid4()),
        organisation_id=org.id,
        application_id=app.id,
        version_number=1,
        status="frozen",
        package_hash="a" * 64,
    )
    db.add(ver)
    await db.flush()
    db.add(
        ApplicationVersionDocument(
            organisation_id=org.id,
            version_id=ver.id,
            document_id=doc.id,
            filename=doc.filename,
            content_hash=ch,
            role="evidence",
        )
    )
    tok = ApprovalToken(
        token=str(uuid.uuid4()),
        application_id=app.id,
        organisation_id=org.id,
        action="external_submit",
        status=token_status,
        application_version_id=ver.id,
        package_hash=ver.package_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.add(tok)
    await db.flush()
    return org, doc, app, tok, ver


@pytest.mark.asyncio
async def test_revoke_returns_pending_approval_to_draft_and_revokes_token():
    async with SessionLocal() as db:
        org, doc, app, tok, ver = await _seed(db)
        await db.commit()
        doc_id, app_id, tok_id = doc.id, app.id, tok.id

    async with SessionLocal() as db:
        doc = await db.get(Document, doc_id)
        summary = await revoke_document_trust(
            db, document=doc, reason="signature_stale", actor_user_id="admin-1"
        )
        await db.commit()
        assert summary["first_revocation"] is True
        assert summary["approval_tokens_revoked"] == 1
        assert app_id in summary["applications_returned_to_draft"]

        doc2 = await db.get(Document, doc_id)
        assert doc2.trust_revoked_at is not None
        assert doc2.trust_revoke_reason == "signature_stale"
        assert doc2.scan_status == SCAN_PENDING

        with pytest.raises(HTTPException) as ei:
            require_document_available(doc2, action="extract")
        assert ei.value.status_code == 403

        app2 = await db.get(Application, app_id)
        assert app2.status == "draft"

        tok2 = await db.get(ApprovalToken, tok_id)
        assert tok2.status == "revoked"


@pytest.mark.asyncio
async def test_revoke_idempotent_preserves_first_reason_and_timestamp():
    async with SessionLocal() as db:
        _, doc, app, tok, _ = await _seed(db)
        await db.commit()
        doc_id = doc.id

    async with SessionLocal() as db:
        doc = await db.get(Document, doc_id)
        s1 = await revoke_document_trust(db, document=doc, reason="first-reason")
        await db.commit()
        first_at = s1["trust_revoked_at"]

    async with SessionLocal() as db:
        doc = await db.get(Document, doc_id)
        s2 = await revoke_document_trust(db, document=doc, reason="second-reason")
        await db.commit()
        assert s2["first_revocation"] is False
        assert s2["reason"] == "first-reason"
        assert s2["trust_revoked_at"] == first_at
        doc2 = await db.get(Document, doc_id)
        assert doc2.trust_revoke_reason == "first-reason"


@pytest.mark.asyncio
async def test_revoke_submitted_keeps_status_revokes_pending_token():
    async with SessionLocal() as db:
        _, doc, app, tok, _ = await _seed(
            db, app_status="submitted", token_status="pending"
        )
        await db.commit()
        doc_id, app_id, tok_id = doc.id, app.id, tok.id

    async with SessionLocal() as db:
        doc = await db.get(Document, doc_id)
        summary = await revoke_document_trust(db, document=doc, reason="post_submit")
        await db.commit()
        assert summary["applications_returned_to_draft"] == []
        assert app_id in summary["post_submission_incidents"]
        assert summary["approval_tokens_revoked"] == 1

        app2 = await db.get(Application, app_id)
        assert app2.status == "submitted"
        tok2 = await db.get(ApprovalToken, tok_id)
        assert tok2.status == "revoked"


@pytest.mark.asyncio
async def test_revoke_does_not_touch_consumed_token():
    async with SessionLocal() as db:
        _, doc, app, tok, _ = await _seed(
            db, app_status="submitted", token_status="consumed"
        )
        await db.commit()
        doc_id, app_id, tok_id = doc.id, app.id, tok.id

    async with SessionLocal() as db:
        doc = await db.get(Document, doc_id)
        summary = await revoke_document_trust(db, document=doc, reason="post_submit_finding")
        await db.commit()
        assert summary["approval_tokens_revoked"] == 0
        assert app_id in summary["post_submission_incidents"]

        app2 = await db.get(Application, app_id)
        assert app2.status == "submitted"
        tok2 = await db.get(ApprovalToken, tok_id)
        assert tok2.status == "consumed"


@pytest.mark.asyncio
async def test_empty_reason_rejected():
    async with SessionLocal() as db:
        _, doc, _, _, _ = await _seed(db)
        await db.commit()
        with pytest.raises(ValueError):
            await revoke_document_trust(db, document=doc, reason="   ")
