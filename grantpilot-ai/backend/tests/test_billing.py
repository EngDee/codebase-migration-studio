"""Stripe signature verification + payment event idempotency + dry-run checkout."""
import hashlib
import hmac
import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.db import Base, engine, init_db
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def prepare_db(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_BILLING_DRY_RUN", "true")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_secret")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    get_settings.cache_clear()
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    get_settings.cache_clear()


def _sign(payload: bytes, secret: str = "whsec_test_secret") -> str:
    ts = str(int(time.time()))
    signed = f"{ts}.".encode("utf-8") + payload
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


@pytest.mark.asyncio
async def test_stripe_webhook_rejects_bad_signature():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = json.dumps({"id": "evt_1", "type": "checkout.session.completed", "data": {"object": {}}}).encode()
        res = await client.post(
            "/api/v1/billing/webhooks/stripe",
            content=payload,
            headers={"Stripe-Signature": "t=1,v1=deadbeef", "Content-Type": "application/json"},
        )
        assert res.status_code == 400


@pytest.mark.asyncio
async def test_stripe_webhook_idempotent():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        body = {
            "id": "evt_idem_1",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "amount_total": 1500,
                    "currency": "usd",
                    "metadata": {"organisation_id": "org-x"},
                }
            },
        }
        payload = json.dumps(body).encode()
        sig = _sign(payload)
        first = await client.post(
            "/api/v1/billing/webhooks/stripe",
            content=payload,
            headers={"Stripe-Signature": sig, "Content-Type": "application/json"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["duplicate"] is False
        second = await client.post(
            "/api/v1/billing/webhooks/stripe",
            content=payload,
            headers={"Stripe-Signature": sig, "Content-Type": "application/json"},
        )
        assert second.status_code == 200
        assert second.json()["duplicate"] is True


@pytest.mark.asyncio
async def test_checkout_and_health_dry_run():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "bill@example.com",
                "password": "password123",
                "organisation_name": "Bill Org",
            },
        )
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        checkout = await client.post(
            "/api/v1/billing/stripe/checkout",
            headers=headers,
            json={"amount_cents": 2000, "currency": "usd"},
        )
        assert checkout.status_code == 200, checkout.text
        assert checkout.json()["mode"] == "dry_run"

        stk = await client.post(
            "/api/v1/billing/daraja/stk",
            headers=headers,
            json={"phone": "0712345678", "amount": 100},
        )
        assert stk.status_code == 200
        assert stk.json()["mode"] == "dry_run"

        pesa = await client.post(
            "/api/v1/billing/pesapal/order",
            headers=headers,
            json={"amount": 100.0, "currency": "KES", "email": "bill@example.com"},
        )
        assert pesa.status_code == 200
        assert pesa.json()["mode"] == "dry_run"

        # Public billing health — founders must NOT use platform-admin CMS routes
        health = await client.get("/api/v1/billing/health")
        assert health.status_code == 200
        providers = {p["provider"] for p in health.json()["providers"]}
        assert providers == {"stripe", "daraja", "pesapal"}

        # Ordinary founder is denied platform admin health
        admin_h = await client.get("/api/v1/admin/payment-methods/health", headers=headers)
        assert admin_h.status_code == 403
