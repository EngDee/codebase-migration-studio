from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    GRANTPILOT_JWT_SECRET: str = "dev-only-change-me"
    GRANTPILOT_DATABASE_URL: str = "sqlite+aiosqlite:///:memory:"
    GRANTPILOT_CORS_ORIGINS: str = "http://localhost:5173"
    GRANTPILOT_STORAGE_ROOT: str = "./storage_data"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
