"""Pesapal API 3.0 order submit + IPN acknowledgment (sandbox-aware)."""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from app.config import get_settings


def _base_url() -> str:
    if get_settings().PESAPAL_ENV.lower() == "production":
        return "https://pay.pesapal.com/v3"
    return "https://cybqa.pesapal.com/pesapalv3"


def pesapal_configured() -> bool:
    s = get_settings()
    return bool(s.PESAPAL_CONSUMER_KEY and s.PESAPAL_CONSUMER_SECRET)


async def submit_order(
    *,
    organisation_id: str,
    amount: float,
    currency: str,
    description: str,
    callback_url: str,
    email: str,
) -> dict[str, Any]:
    settings = get_settings()
    if settings.GRANTPILOT_BILLING_DRY_RUN or not pesapal_configured():
        return {
            "order_tracking_id": f"dry-pesa-{organisation_id[:8]}-{uuid4().hex[:8]}",
            "redirect_url": callback_url,
            "mode": "dry_run",
            "amount": amount,
            "currency": currency,
        }

    import httpx

    async with httpx.AsyncClient(timeout=30.0) as client:
        auth_resp = await client.post(
            f"{_base_url()}/api/Auth/RequestToken",
            json={
                "consumer_key": settings.PESAPAL_CONSUMER_KEY,
                "consumer_secret": settings.PESAPAL_CONSUMER_SECRET,
            },
        )
        if auth_resp.status_code >= 400:
            raise HTTPException(status_code=502, detail="Pesapal auth failed")
        token = auth_resp.json().get("token")
        order = {
            "id": str(uuid4()),
            "currency": currency,
            "amount": amount,
            "description": description[:100],
            "callback_url": callback_url,
            "notification_id": settings.PESAPAL_IPN_ID,
            "billing_address": {
                "email_address": email,
                "country_code": "KE",
            },
        }
        order_resp = await client.post(
            f"{_base_url()}/api/Transactions/SubmitOrderRequest",
            json=order,
            headers={"Authorization": f"Bearer {token}"},
        )
        if order_resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"Pesapal order failed: {order_resp.text[:300]}")
        data = order_resp.json()
        data["mode"] = "live"
        return data


def parse_ipn(params: dict) -> dict[str, Any]:
    tracking = params.get("OrderTrackingId") or params.get("order_tracking_id") or "unknown"
    return {
        "provider_event_id": str(tracking),
        "event_type": "ipn",
        "status": "received",
        "raw": params,
    }


def health_ping() -> dict:
    settings = get_settings()
    if settings.GRANTPILOT_BILLING_DRY_RUN:
        return {"provider": "pesapal", "status": "dry_run", "configured": pesapal_configured()}
    if not pesapal_configured():
        return {"provider": "pesapal", "status": "not_configured", "configured": False}
    try:
        import httpx

        r = httpx.post(
            f"{_base_url()}/api/Auth/RequestToken",
            json={
                "consumer_key": settings.PESAPAL_CONSUMER_KEY,
                "consumer_secret": settings.PESAPAL_CONSUMER_SECRET,
            },
            timeout=8.0,
        )
        return {
            "provider": "pesapal",
            "status": "ok" if r.status_code == 200 else "error",
            "configured": True,
            "http_status": r.status_code,
        }
    except Exception as exc:  # noqa: BLE001
        return {"provider": "pesapal", "status": "error", "configured": True, "detail": str(exc)[:200]}
