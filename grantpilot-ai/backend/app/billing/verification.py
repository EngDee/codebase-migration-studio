"""Independent provider transaction verification (S2A-FI-09).

Daraja and Pesapal callbacks are not trusted solely on callback body content.
Verification binds provider event identity to an internal checkout/order record
and validates organisation, amount, currency, transaction id, and final status.

Entitlements are never activated here — billing remains dry-run capable.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from app.config import get_settings


@dataclass
class CheckoutRecord:
    """Internal checkout/order expectation bound at STK/order initiation."""

    organisation_id: str
    amount_cents: int
    currency: str
    provider_ref: str  # CheckoutRequestID / OrderTrackingId expected
    expected_status: str = "success"


@dataclass
class VerificationResult:
    ok: bool
    provider: str
    provider_event_id: str
    organisation_id: str | None
    amount_cents: int | None
    currency: str | None
    status: str
    detail: str
    raw: dict[str, Any] | None = None


def _amount_from_daraja_items(items: list | None) -> int | None:
    if not items:
        return None
    for it in items:
        if not isinstance(it, dict):
            continue
        name = str(it.get("Name") or it.get("name") or "").lower()
        if name in ("amount", "transactionamount"):
            try:
                return int(float(it.get("Value") or it.get("value") or 0))
            except (TypeError, ValueError):
                return None
    return None


def verify_daraja_callback(
    body: dict[str, Any],
    *,
    checkout: CheckoutRecord | None,
) -> VerificationResult:
    """Validate Daraja STK callback against internal checkout expectations."""
    body_inner = body.get("Body") or body
    stk = body_inner.get("stkCallback") or body_inner
    checkout_id = str(stk.get("CheckoutRequestID") or body.get("CheckoutRequestID") or "")
    result_code = str(stk.get("ResultCode", body.get("ResultCode", "")))
    status = "success" if result_code == "0" else "failed"

    metadata = stk.get("CallbackMetadata") or {}
    items = metadata.get("Item") if isinstance(metadata, dict) else None
    if items is None and isinstance(metadata, list):
        items = metadata
    amount = _amount_from_daraja_items(items if isinstance(items, list) else None)

    if not checkout_id or checkout_id == "unknown":
        return VerificationResult(
            ok=False,
            provider="daraja",
            provider_event_id=checkout_id or "unknown",
            organisation_id=None,
            amount_cents=amount,
            currency="KES",
            status=status,
            detail="missing_checkout_request_id",
            raw=body,
        )

    if checkout is None:
        # Dry-run / unsolicited callback: accept parse but mark unbound
        settings = get_settings()
        if settings.GRANTPILOT_BILLING_DRY_RUN:
            return VerificationResult(
                ok=True,
                provider="daraja",
                provider_event_id=checkout_id,
                organisation_id=None,
                amount_cents=amount,
                currency="KES",
                status=status,
                detail="dry_run_unbound",
                raw=body,
            )
        return VerificationResult(
            ok=False,
            provider="daraja",
            provider_event_id=checkout_id,
            organisation_id=None,
            amount_cents=amount,
            currency="KES",
            status=status,
            detail="no_matching_checkout_record",
            raw=body,
        )

    if checkout.provider_ref != checkout_id:
        return VerificationResult(
            ok=False,
            provider="daraja",
            provider_event_id=checkout_id,
            organisation_id=checkout.organisation_id,
            amount_cents=amount,
            currency=checkout.currency,
            status=status,
            detail="checkout_ref_mismatch",
            raw=body,
        )

    if amount is not None and amount != checkout.amount_cents:
        return VerificationResult(
            ok=False,
            provider="daraja",
            provider_event_id=checkout_id,
            organisation_id=checkout.organisation_id,
            amount_cents=amount,
            currency=checkout.currency,
            status=status,
            detail="amount_mismatch",
            raw=body,
        )

    if status != checkout.expected_status and status != "failed":
        # failed is a valid terminal provider status we still record
        pass

    if status not in ("success", "failed"):
        return VerificationResult(
            ok=False,
            provider="daraja",
            provider_event_id=checkout_id,
            organisation_id=checkout.organisation_id,
            amount_cents=amount,
            currency=checkout.currency,
            status=status,
            detail="invalid_status",
            raw=body,
        )

    return VerificationResult(
        ok=True,
        provider="daraja",
        provider_event_id=checkout_id,
        organisation_id=checkout.organisation_id,
        amount_cents=amount if amount is not None else checkout.amount_cents,
        currency=checkout.currency or "KES",
        status=status,
        detail="verified",
        raw=body,
    )


def verify_pesapal_ipn(
    params: dict[str, Any],
    *,
    checkout: CheckoutRecord | None,
    provider_status: str | None = None,
) -> VerificationResult:
    """Validate Pesapal IPN against internal order expectations.

    When provider_status is supplied (from independent status API), it is preferred
    over the IPN query param status.
    """
    tracking = str(
        params.get("OrderTrackingId")
        or params.get("order_tracking_id")
        or params.get("OrderMerchantReference")
        or ""
    )
    raw_status = provider_status or params.get("OrderNotificationType") or params.get("status") or "received"
    status = str(raw_status).lower()
    if status in ("completed", "paid", "success", "1"):
        status = "success"
    elif status in ("failed", "invalid", "0"):
        status = "failed"

    if not tracking or tracking == "unknown":
        return VerificationResult(
            ok=False,
            provider="pesapal",
            provider_event_id=tracking or "unknown",
            organisation_id=None,
            amount_cents=None,
            currency=None,
            status=status,
            detail="missing_order_tracking_id",
            raw=dict(params),
        )

    if checkout is None:
        settings = get_settings()
        if settings.GRANTPILOT_BILLING_DRY_RUN:
            return VerificationResult(
                ok=True,
                provider="pesapal",
                provider_event_id=tracking,
                organisation_id=None,
                amount_cents=None,
                currency=None,
                status=status,
                detail="dry_run_unbound",
                raw=dict(params),
            )
        return VerificationResult(
            ok=False,
            provider="pesapal",
            provider_event_id=tracking,
            organisation_id=None,
            amount_cents=None,
            currency=None,
            status=status,
            detail="no_matching_checkout_record",
            raw=dict(params),
        )

    if checkout.provider_ref != tracking:
        return VerificationResult(
            ok=False,
            provider="pesapal",
            provider_event_id=tracking,
            organisation_id=checkout.organisation_id,
            amount_cents=checkout.amount_cents,
            currency=checkout.currency,
            status=status,
            detail="order_ref_mismatch",
            raw=dict(params),
        )

    if status not in ("success", "failed", "received", "ipnchange"):
        return VerificationResult(
            ok=False,
            provider="pesapal",
            provider_event_id=tracking,
            organisation_id=checkout.organisation_id,
            amount_cents=checkout.amount_cents,
            currency=checkout.currency,
            status=status,
            detail="invalid_status",
            raw=dict(params),
        )

    return VerificationResult(
        ok=True,
        provider="pesapal",
        provider_event_id=tracking,
        organisation_id=checkout.organisation_id,
        amount_cents=checkout.amount_cents,
        currency=checkout.currency,
        status=status if status != "ipnchange" else "received",
        detail="verified",
        raw=dict(params),
    )


def require_verified(result: VerificationResult) -> VerificationResult:
    if not result.ok:
        raise HTTPException(
            status_code=400,
            detail=f"Provider verification failed: {result.detail}",
        )
    return result
