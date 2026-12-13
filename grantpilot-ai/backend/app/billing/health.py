"""Unified payment-methods health panel data."""
from app.billing import daraja, pesapal, stripe_provider


def payment_methods_health() -> dict:
    providers = [
        stripe_provider.health_ping(),
        daraja.health_ping(),
        pesapal.health_ping(),
    ]
    return {
        "service": "grantpilot-billing",
        "providers": providers,
        "note": "Secrets are never returned. dry_run means no live provider calls.",
    }
