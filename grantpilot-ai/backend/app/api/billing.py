"""Billing checkout + provider webhooks (signature / callback verified)."""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.billing import daraja, pesapal, stripe_provider
from app.billing.idempotency import record_event
from app.billing.health import payment_methods_health
from app.billing.verification import (
    CheckoutRecord,
    require_verified,
    verify_daraja_callback,
    verify_pesapal_ipn,
)
from app.deps import CurrentContext, DbSession, write_audit
from app.rbac import require_role

router = APIRouter(prefix="/api/v1/billing", tags=["billing"])

# In-process checkout expectations for dry-run / test binding.
# Production should persist these; Stage 2A keeps billing dry-run only.
_CHECKOUT_EXPECTATIONS: dict[tuple[str, str], CheckoutRecord] = {}


class StripeCheckoutIn(BaseModel):
    amount_cents: int = Field(ge=50, le=10_000_00)
    currency: str = "usd"
    success_url: str = "http://localhost:5173/?paid=1"
    cancel_url: str = "http://localhost:5173/?paid=0"


class StkPushIn(BaseModel):
    phone: str = Field(min_length=10, max_length=15)
    amount: int = Field(ge=1, le=150000)
    description: str = "GrantPilot"


class PesapalOrderIn(BaseModel):
    amount: float = Field(gt=0)
    currency: str = "KES"
    description: str = "GrantPilot"
    callback_url: str = "http://localhost:5173/?pesapal=1"
    email: str


@router.get("/health")
async def billing_health():
    return payment_methods_health()


@router.post("/stripe/checkout")
async def stripe_checkout(body: StripeCheckoutIn, ctx: CurrentContext, db: DbSession):
    require_role(ctx, "billing_admin")
    session = stripe_provider.create_checkout_session(
        organisation_id=ctx["organisation_id"],
        amount_cents=body.amount_cents,
        currency=body.currency,
        success_url=body.success_url,
        cancel_url=body.cancel_url,
    )
    await write_audit(
        db,
        "billing.stripe.checkout",
        ctx["organisation_id"],
        ctx["user_id"],
        session.get("id"),
    )
    await db.commit()
    return session


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    db: DbSession,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
):
    payload = await request.body()
    event = stripe_provider.verify_stripe_signature(payload, stripe_signature)
    event_id = str(event.get("id") or "")
    if not event_id:
        raise HTTPException(status_code=400, detail="Missing event id")
    event_type = str(event.get("type") or "unknown")
    data_obj = (event.get("data") or {}).get("object") or {}
    org_id = (data_obj.get("metadata") or {}).get("organisation_id")
    amount = data_obj.get("amount_total")
    currency = data_obj.get("currency")

    row, created = await record_event(
        db,
        provider="stripe",
        provider_event_id=event_id,
        event_type=event_type,
        status="processed",
        organisation_id=org_id,
        amount_cents=int(amount) if amount is not None else None,
        currency=currency,
        payload={"type": event_type, "id": event_id},
    )
    await write_audit(db, "billing.stripe.webhook", org_id, None, f"{event_id}:{created}")
    await db.commit()
    return {"received": True, "duplicate": not created, "event_id": row.provider_event_id}


@router.post("/daraja/stk")
async def daraja_stk(body: StkPushIn, ctx: CurrentContext, db: DbSession):
    require_role(ctx, "billing_admin")
    phone = body.phone.replace(" ", "").replace("+", "")
    if phone.startswith("0"):
        phone = "254" + phone[1:]
    result = await daraja.stk_push(
        phone=phone,
        amount=body.amount,
        account_reference=ctx["organisation_id"],
        description=body.description,
    )
    checkout_id = str(result.get("CheckoutRequestID") or "")
    if checkout_id:
        _CHECKOUT_EXPECTATIONS[("daraja", checkout_id)] = CheckoutRecord(
            organisation_id=ctx["organisation_id"],
            amount_cents=int(body.amount),
            currency="KES",
            provider_ref=checkout_id,
            expected_status="success",
        )
    await write_audit(
        db,
        "billing.daraja.stk",
        ctx["organisation_id"],
        ctx["user_id"],
        checkout_id or None,
    )
    await db.commit()
    return result


@router.post("/webhooks/daraja")
async def daraja_webhook(request: Request, db: DbSession):
    body = await request.json()
    parsed = daraja.parse_callback(body)
    event_id = parsed["provider_event_id"]
    checkout = _CHECKOUT_EXPECTATIONS.get(("daraja", event_id))
    verified = require_verified(verify_daraja_callback(body, checkout=checkout))

    row, created = await record_event(
        db,
        provider="daraja",
        provider_event_id=verified.provider_event_id,
        event_type=parsed["event_type"],
        status=verified.status,
        organisation_id=verified.organisation_id,
        amount_cents=verified.amount_cents,
        currency=verified.currency,
        payload=parsed.get("raw"),
    )
    await write_audit(
        db,
        "billing.daraja.callback",
        verified.organisation_id,
        None,
        f"{row.provider_event_id}:{created}:{verified.detail}",
    )
    await db.commit()
    return {
        "ResultCode": 0,
        "ResultDesc": "Accepted",
        "duplicate": not created,
        "verified": verified.detail,
    }


@router.post("/pesapal/order")
async def pesapal_order(body: PesapalOrderIn, ctx: CurrentContext, db: DbSession):
    require_role(ctx, "billing_admin")
    result = await pesapal.submit_order(
        organisation_id=ctx["organisation_id"],
        amount=body.amount,
        currency=body.currency,
        description=body.description,
        callback_url=body.callback_url,
        email=body.email,
    )
    tracking = str(result.get("order_tracking_id") or result.get("order_tracking_id") or "")
    if tracking:
        _CHECKOUT_EXPECTATIONS[("pesapal", tracking)] = CheckoutRecord(
            organisation_id=ctx["organisation_id"],
            amount_cents=int(round(float(body.amount) * 100)),
            currency=body.currency,
            provider_ref=tracking,
            expected_status="success",
        )
    await write_audit(
        db,
        "billing.pesapal.order",
        ctx["organisation_id"],
        ctx["user_id"],
        tracking or None,
    )
    await db.commit()
    return result


@router.get("/webhooks/pesapal")
async def pesapal_ipn(request: Request, db: DbSession):
    params = dict(request.query_params)
    parsed = pesapal.parse_ipn(params)
    event_id = parsed["provider_event_id"]
    checkout = _CHECKOUT_EXPECTATIONS.get(("pesapal", event_id))
    verified = require_verified(verify_pesapal_ipn(params, checkout=checkout))

    row, created = await record_event(
        db,
        provider="pesapal",
        provider_event_id=verified.provider_event_id,
        event_type=parsed["event_type"],
        status=verified.status,
        organisation_id=verified.organisation_id,
        amount_cents=verified.amount_cents,
        currency=verified.currency,
        payload=parsed.get("raw"),
    )
    await write_audit(
        db,
        "billing.pesapal.ipn",
        verified.organisation_id,
        None,
        f"{row.provider_event_id}:{created}:{verified.detail}",
    )
    await db.commit()
    return {
        "orderNotificationType": "IPNCHANGE",
        "orderTrackingId": row.provider_event_id,
        "duplicate": not created,
        "verified": verified.detail,
    }
