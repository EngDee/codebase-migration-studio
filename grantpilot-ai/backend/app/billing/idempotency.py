"""Record provider events once — safe webhook retries."""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PaymentEvent


async def already_processed(db: AsyncSession, provider: str, provider_event_id: str) -> PaymentEvent | None:
    result = await db.execute(
        select(PaymentEvent).where(
            PaymentEvent.provider == provider,
            PaymentEvent.provider_event_id == provider_event_id,
        )
    )
    return result.scalar_one_or_none()


async def record_event(
    db: AsyncSession,
    *,
    provider: str,
    provider_event_id: str,
    event_type: str,
    status: str = "processed",
    organisation_id: str | None = None,
    amount_cents: int | None = None,
    currency: str | None = None,
    payload: dict | None = None,
) -> tuple[PaymentEvent, bool]:
    """Returns (event, created). created=False if duplicate."""
    existing = await already_processed(db, provider, provider_event_id)
    if existing:
        return existing, False
    row = PaymentEvent(
        provider=provider,
        provider_event_id=provider_event_id,
        event_type=event_type,
        status=status,
        organisation_id=organisation_id,
        amount_cents=amount_cents,
        currency=currency,
        payload_json=json.dumps(payload) if payload is not None else None,
    )
    db.add(row)
    await db.flush()
    return row, True
