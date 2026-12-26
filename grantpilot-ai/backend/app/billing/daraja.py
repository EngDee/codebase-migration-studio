"""Safaricom Daraja STK Push + callback handling (sandbox-aware)."""
from __future__ import annotations

import base64
from datetime import datetime
from typing import Any

from fastapi import HTTPException

from app.config import get_settings


def _base_url() -> str:
    env = get_settings().DARAJA_ENV.lower()
    if env == "production":
        return "https://api.safaricom.co.ke"
    return "https://sandbox.safaricom.co.ke"


def daraja_configured() -> bool:
    s = get_settings()
    return bool(s.DARAJA_CONSUMER_KEY and s.DARAJA_CONSUMER_SECRET and s.DARAJA_SHORTCODE and s.DARAJA_PASSKEY)


def _password(shortcode: str, passkey: str, timestamp: str) -> str:
    raw = f"{shortcode}{passkey}{timestamp}"
    return base64.b64encode(raw.encode("utf-8")).decode("utf-8")


async def stk_push(
    *,
    phone: str,
    amount: int,
    account_reference: str,
    description: str,
) -> dict[str, Any]:
    settings = get_settings()
    if settings.GRANTPILOT_BILLING_DRY_RUN or not daraja_configured():
        return {
            "MerchantRequestID": f"dry-mreq-{account_reference[:12]}",
            "CheckoutRequestID": f"dry-creq-{account_reference[:12]}",
            "ResponseCode": "0",
            "ResponseDescription": "Dry-run STK accepted",
            "mode": "dry_run",
        }

    import httpx

    token_url = f"{_base_url()}/oauth/v1/generate?grant_type=client_credentials"
    async with httpx.AsyncClient(timeout=30.0) as client:
        auth = (settings.DARAJA_CONSUMER_KEY or "", settings.DARAJA_CONSUMER_SECRET or "")
        tr = await client.get(token_url, auth=auth)
        if tr.status_code != 200:
            raise HTTPException(status_code=502, detail="Daraja OAuth failed")
        access = tr.json().get("access_token")
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        payload = {
            "BusinessShortCode": settings.DARAJA_SHORTCODE,
            "Password": _password(settings.DARAJA_SHORTCODE or "", settings.DARAJA_PASSKEY or "", timestamp),
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": amount,
            "PartyA": phone,
            "PartyB": settings.DARAJA_SHORTCODE,
            "PhoneNumber": phone,
            "CallBackURL": settings.DARAJA_CALLBACK_URL or "https://example.com/api/v1/billing/webhooks/daraja",
            "AccountReference": account_reference[:12],
            "TransactionDesc": description[:13],
        }
        stk_url = f"{_base_url()}/mpesa/stkpush/v1/processrequest"
        resp = await client.post(
            stk_url,
            json=payload,
            headers={"Authorization": f"Bearer {access}"},
        )
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"Daraja STK failed: {resp.text[:300]}")
        data = resp.json()
        data["mode"] = "live"
        return data


def parse_callback(body: dict) -> dict[str, Any]:
    """Normalize STK callback body."""
    body_inner = body.get("Body") or body
    stk = body_inner.get("stkCallback") or body_inner
    checkout_id = stk.get("CheckoutRequestID") or body.get("CheckoutRequestID") or "unknown"
    result_code = str(stk.get("ResultCode", body.get("ResultCode", "")))
    return {
        "provider_event_id": str(checkout_id),
        "event_type": "stk_callback",
        "status": "success" if result_code == "0" else "failed",
        "result_code": result_code,
        "raw": body,
    }


def health_ping() -> dict:
    settings = get_settings()
    if settings.GRANTPILOT_BILLING_DRY_RUN:
        return {"provider": "daraja", "status": "dry_run", "configured": daraja_configured()}
    if not daraja_configured():
        return {"provider": "daraja", "status": "not_configured", "configured": False}
    try:
        import httpx

        token_url = f"{_base_url()}/oauth/v1/generate?grant_type=client_credentials"
        r = httpx.get(
            token_url,
            auth=(settings.DARAJA_CONSUMER_KEY or "", settings.DARAJA_CONSUMER_SECRET or ""),
            timeout=8.0,
        )
        return {
            "provider": "daraja",
            "status": "ok" if r.status_code == 200 else "error",
            "configured": True,
            "http_status": r.status_code,
        }
    except Exception as exc:  # noqa: BLE001
        return {"provider": "daraja", "status": "error", "configured": True, "detail": str(exc)[:200]}
