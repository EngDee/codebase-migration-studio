"""Stripe Checkout session (dry-run) + webhook signature verification."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import HTTPException

from app.config import get_settings


def stripe_configured() -> bool:
    s = get_settings()
    return bool(s.STRIPE_SECRET_KEY and s.STRIPE_WEBHOOK_SECRET)


def create_checkout_session(
    *,
    organisation_id: str,
    amount_cents: int,
    currency: str = "usd",
    success_url: str,
    cancel_url: str,
) -> dict[str, Any]:
    settings = get_settings()
    if settings.GRANTPILOT_BILLING_DRY_RUN or not settings.STRIPE_SECRET_KEY:
        return {
            "id": f"cs_test_dry_{organisation_id[:8]}",
            "url": success_url,
            "mode": "dry_run",
            "amount_cents": amount_cents,
            "currency": currency,
        }
    # Live path: prefer official SDK when keys present — kept minimal to avoid hard dep failures in CI
    try:
        import stripe

        stripe.api_key = settings.STRIPE_SECRET_KEY
        session = stripe.checkout.Session.create(
            mode="payment",
            success_url=success_url,
            cancel_url=cancel_url,
            line_items=[
                {
                    "price_data": {
                        "currency": currency,
                        "product_data": {"name": "GrantPilot subscription"},
                        "unit_amount": amount_cents,
                    },
                    "quantity": 1,
                }
            ],
            metadata={"organisation_id": organisation_id},
        )
        return {"id": session.id, "url": session.url, "mode": "live"}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Stripe error: {exc}") from exc


def verify_stripe_signature(payload: bytes, sig_header: str | None, tolerance: int = 300) -> dict:
    """Verify Stripe-Signature (t=...,v1=...) using webhook secret."""
    settings = get_settings()
    secret = settings.STRIPE_WEBHOOK_SECRET
    if not secret:
        raise HTTPException(status_code=503, detail="Stripe webhook secret not configured")
    if not sig_header:
        raise HTTPException(status_code=400, detail="Missing Stripe-Signature")

    parts = {}
    for item in sig_header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts.setdefault(k.strip(), []).append(v.strip())

    try:
        timestamp = parts["t"][0]
        signatures = parts.get("v1", [])
    except (KeyError, IndexError) as exc:
        raise HTTPException(status_code=400, detail="Invalid Stripe-Signature header") from exp

    if abs(time.time() - int(timestamp)) > tolerance:
        raise HTTPException(status_code=400, detail="Stripe webhook timestamp outside tolerance")

    signed = f"{timestamp}.".encode("utf-8") + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in signatures):
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")

    try:
        return json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc


def health_ping() -> dict:
    settings = get_settings()
    if settings.GRANTPILOT_BILLING_DRY_RUN:
        return {"provider": "stripe", "status": "dry_run", "configured": stripe_configured()}
    if not settings.STRIPE_SECRET_KEY:
        return {"provider": "stripe", "status": "not_configured", "configured": False}
    try:
        import httpx

        r = httpx.get(
            "https://api.stripe.com/v1/balance",
            auth=(settings.STRIPE_SECRET_KEY, ""),
            timeout=8.0,
        )
        ok = r.status_code < 500
        return {
            "provider": "stripe",
            "status": "ok" if r.status_code == 200 else "error",
            "configured": True,
            "http_status": r.status_code,
            "reachable": ok,
        }
    except Exception as exc:  # noqa: BLE001
        return {"provider": "stripe", "status": "error", "configured": True, "detail": str(exc)[:200]}
