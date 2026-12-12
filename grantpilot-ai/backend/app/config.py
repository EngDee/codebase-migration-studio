from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    GRANTPILOT_JWT_SECRET: str = "dev-only-change-me"
    GRANTPILOT_DATABASE_URL: str = "sqlite+aiosqlite:///:memory:"
    GRANTPILOT_CORS_ORIGINS: str = "http://localhost:5173"
    GRANTPILOT_STORAGE_ROOT: str = "./storage_data"
    # local | s3 (MinIO-compatible)
    GRANTPILOT_STORAGE_BACKEND: str = "local"
    GRANTPILOT_S3_ENDPOINT: str | None = None
    GRANTPILOT_S3_ACCESS_KEY: str | None = None
    GRANTPILOT_S3_SECRET_KEY: str | None = None
    GRANTPILOT_S3_BUCKET: str = "grantpilot-docs"
    GRANTPILOT_S3_REGION: str = "us-east-1"
    GRANTPILOT_REDIS_URL: str = "redis://localhost:6379/0"
    GRANTPILOT_SMTP_HOST: str = "localhost"
    GRANTPILOT_SMTP_PORT: int = 1025
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
