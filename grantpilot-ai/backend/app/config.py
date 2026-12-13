from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    GRANTPILOT_JWT_SECRET: str = "dev-only-change-me"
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

    # Billing — never commit real secrets; empty = provider disabled
    GRANTPILOT_BILLING_DRY_RUN: bool = True
    STRIPE_SECRET_KEY: str | None = None
    STRIPE_WEBHOOK_SECRET: str | None = None
    STRIPE_PUBLISHABLE_KEY: str | None = None
    DARAJA_CONSUMER_KEY: str | None = None
    DARAJA_CONSUMER_SECRET: str | None = None
    DARAJA_SHORTCODE: str | None = None
    DARAJA_PASSKEY: str | None = None
    DARAJA_CALLBACK_URL: str | None = None
    DARAJA_ENV: str = "sandbox"  # sandbox | production
    PESAPAL_CONSUMER_KEY: str | None = None
    PESAPAL_CONSUMER_SECRET: str | None = None
    PESAPAL_IPN_ID: str | None = None
    PESAPAL_ENV: str = "sandbox"
    GRANTPILOT_ADMIN_API_KEY: str | None = None  # optional gate for /admin health writes later

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
