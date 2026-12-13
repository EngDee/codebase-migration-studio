"""DB-backed platform settings for admin CMS. Secrets never returned in full."""
from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import SystemSetting

# Known setting keys (CMS catalog)
SETTING_CATALOG: list[dict[str, Any]] = [
    {"key": "stripe.secret_key", "category": "billing", "is_secret": True, "label": "Stripe secret key"},
    {"key": "stripe.webhook_secret", "category": "billing", "is_secret": True, "label": "Stripe webhook secret"},
    {"key": "stripe.publishable_key", "category": "billing", "is_secret": False, "label": "Stripe publishable key"},
    {"key": "daraja.consumer_key", "category": "billing", "is_secret": True, "label": "Daraja consumer key"},
    {"key": "daraja.consumer_secret", "category": "billing", "is_secret": True, "label": "Daraja consumer secret"},
    {"key": "daraja.shortcode", "category": "billing", "is_secret": False, "label": "Daraja shortcode"},
    {"key": "daraja.passkey", "category": "billing", "is_secret": True, "label": "Daraja passkey"},
    {"key": "daraja.callback_url", "category": "billing", "is_secret": False, "label": "Daraja callback URL"},
    {"key": "daraja.env", "category": "billing", "is_secret": False, "label": "Daraja env (sandbox|production)"},
    {"key": "pesapal.consumer_key", "category": "billing", "is_secret": True, "label": "Pesapal consumer key"},
    {"key": "pesapal.consumer_secret", "category": "billing", "is_secret": True, "label": "Pesapal consumer secret"},
    {"key": "pesapal.ipn_id", "category": "billing", "is_secret": False, "label": "Pesapal IPN id"},
    {"key": "pesapal.env", "category": "billing", "is_secret": False, "label": "Pesapal env"},
    {"key": "flags.discovery_enabled", "category": "flags", "is_secret": False, "label": "Discovery enabled"},
    {"key": "flags.billing_enabled", "category": "flags", "is_secret": False, "label": "Billing enabled"},
    {"key": "discovery.allowlist_json", "category": "discovery", "is_secret": False, "label": "Discovery allowlist (JSON)"},
]


def _fernet():
    from cryptography.fernet import Fernet

    secret = get_settings().GRANTPILOT_JWT_SECRET.encode("utf-8")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret).digest())
    return Fernet(key)


def encrypt_value(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_value(token: str) -> str:
    return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 8:
        return "••••••••"
    return f"{value[:4]}…{value[-4:]}"


async def get_raw(db: AsyncSession, key: str) -> str | None:
    row = await db.get(SystemSetting, key)
    if not row or row.value is None:
        return None
    if row.is_secret:
        try:
            return decrypt_value(row.value)
        except Exception:  # noqa: BLE001
            return None
    return row.value


async def upsert_setting(
    db: AsyncSession,
    *,
    key: str,
    value: str | None,
    is_secret: bool,
    category: str,
    updated_by: str | None,
) -> SystemSetting:
    row = await db.get(SystemSetting, key)
    stored = value
    if value is not None and is_secret and value != "":
        stored = encrypt_value(value)
    if row is None:
        row = SystemSetting(
            key=key,
            value=stored,
            is_secret=is_secret,
            category=category,
            updated_by=updated_by,
        )
        db.add(row)
    else:
        # Empty string on secret fields means "leave unchanged"
        if is_secret and (value is None or value == ""):
            pass
        else:
            row.value = stored
        row.is_secret = is_secret
        row.category = category
        row.updated_by = updated_by
    await db.flush()
    return row


async def list_settings_public(db: AsyncSession) -> list[dict[str, Any]]:
    result = await db.execute(select(SystemSetting))
    by_key = {r.key: r for r in result.scalars().all()}
    out: list[dict[str, Any]] = []
    for meta in SETTING_CATALOG:
        row = by_key.get(meta["key"])
        configured = bool(row and row.value)
        display = None
        if row and row.value and not meta["is_secret"]:
            display = row.value
        elif row and row.value and meta["is_secret"]:
            try:
                display = mask_secret(decrypt_value(row.value))
            except Exception:  # noqa: BLE001
                display = "••••••••"
        out.append(
            {
                "key": meta["key"],
                "label": meta["label"],
                "category": meta["category"],
                "is_secret": meta["is_secret"],
                "configured": configured,
                "value": display,
            }
        )
    return out


async def get_discovery_allowlist(db: AsyncSession) -> dict:
    raw = await get_raw(db, "discovery.allowlist_json")
    if not raw:
        from app.discovery.allowlist import load_allowlist

        return {"version": 1, "sources": load_allowlist()}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"version": 1, "sources": [], "error": "invalid JSON in store"}
