from functools import lru_cache
import os

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings

_INSECURE_JWT_DEFAULTS = frozenset(
    {
        "dev-only-change-me",
        "change-me",
        "secret",
        "jwt-secret",
    }
)


class Settings(BaseSettings):
    GRANTPILOT_ENV: str = "development"  # development | test | production
    GRANTPILOT_JWT_SECRET: str = "dev-only-change-me"
    # Separate from JWT — used to encrypt Admin CMS secrets at rest
    GRANTPILOT_SETTINGS_ENCRYPTION_KEY: str | None = None
    GRANTPILOT_DATABASE_URL: str = "sqlite+aiosqlite:///:memory:"
    GRANTPILOT_CORS_ORIGINS: str = "http://localhost:5173"
    GRANTPILOT_STORAGE_ROOT: str = "./storage_data"
    GRANTPILOT_STORAGE_BACKEND: str = "local"
    GRANTPILOT_S3_ENDPOINT: str | None = None
    GRANTPILOT_S3_ACCESS_KEY: str | None = None
    GRANTPILOT_S3_SECRET_KEY: str | None = None
    GRANTPILOT_S3_BUCKET: str = "grantpilot-docs"
    GRANTPILOT_S3_REGION: str = "us-east-1"
    GRANTPILOT_REDIS_URL: str = "redis://localhost:6379/0"
    GRANTPILOT_SMTP_HOST: str = "localhost"
    GRANTPILOT_SMTP_PORT: int = 1025
    GRANTPILOT_SMTP_FROM: str = "noreply@grantpilot.local"
    GRANTPILOT_SMTP_USERNAME: str | None = None
    GRANTPILOT_SMTP_PASSWORD: str | None = None
    GRANTPILOT_SMTP_USE_TLS: bool = False
    GRANTPILOT_SMTP_DRY_RUN: bool = True

    GRANTPILOT_BILLING_DRY_RUN: bool = True
    STRIPE_SECRET_KEY: str | None = None
    STRIPE_WEBHOOK_SECRET: str | None = None
    STRIPE_PUBLISHABLE_KEY: str | None = None
    DARAJA_CONSUMER_KEY: str | None = None
    DARAJA_CONSUMER_SECRET: str | None = None
    DARAJA_SHORTCODE: str | None = None
    DARAJA_PASSKEY: str | None = None
    DARAJA_CALLBACK_URL: str | None = None
    DARAJA_ENV: str = "sandbox"
    PESAPAL_CONSUMER_KEY: str | None = None
    PESAPAL_CONSUMER_SECRET: str | None = None
    PESAPAL_IPN_ID: str | None = None
    PESAPAL_ENV: str = "sandbox"
    # Comma-separated emails bootstrapped as platform admins (optional)
    GRANTPILOT_PLATFORM_ADMIN_EMAILS: str = ""

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    class Config:
        env_file = ".env"
        case_sensitive = True

    @model_validator(mode="after")
    def fail_closed_in_production(self):
        env = (self.GRANTPILOT_ENV or "development").lower()
        if env == "production":
            if self.GRANTPILOT_JWT_SECRET in _INSECURE_JWT_DEFAULTS or len(self.GRANTPILOT_JWT_SECRET) < 32:
                raise ValueError(
                    "Production requires GRANTPILOT_JWT_SECRET (>=32 chars, not a default value)"
                )
            if not self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY or len(self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY) < 32:
                raise ValueError(
                    "Production requires GRANTPILOT_SETTINGS_ENCRYPTION_KEY (>=32 chars), separate from JWT"
                )
        return self

    def settings_encryption_material(self) -> str:
        """Material for Fernet key derivation — never reuse JWT secret in production path."""
        if self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY:
            return self.GRANTPILOT_SETTINGS_ENCRYPTION_KEY
        env = (self.GRANTPILOT_ENV or "development").lower()
        if env in ("development", "test"):
            # Dev/test only fallback so local tooling works; production validator blocks missing key
            return f"dev-fallback::{self.GRANTPILOT_JWT_SECRET}"
        raise RuntimeError("GRANTPILOT_SETTINGS_ENCRYPTION_KEY is required")


@lru_cache
def get_settings() -> Settings:
    return Settings()
