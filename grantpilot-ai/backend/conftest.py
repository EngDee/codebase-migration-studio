"""Pytest defaults for GrantPilot backend."""
import os

# Fail-open only in automated tests; production fails closed via config validators.
os.environ.setdefault("GRANTPILOT_ENV", "test")
os.environ.setdefault("GRANTPILOT_RATE_LIMIT", "0")
os.environ.setdefault("GRANTPILOT_BILLING_DRY_RUN", "true")
os.environ.setdefault("GRANTPILOT_SMTP_DRY_RUN", "true")
os.environ.setdefault("GRANTPILOT_JWT_SECRET", "ci-test-jwt-secret-not-for-production-use")
os.environ.setdefault(
    "GRANTPILOT_SETTINGS_ENCRYPTION_KEY",
    "ci-test-settings-encryption-key-32b!!",
)
os.environ.setdefault("GRANTPILOT_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
