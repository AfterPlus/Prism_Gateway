from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO = Path(__file__).resolve().parents[2]  # repo root (in a container set DATA_DIR and use env vars)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO / ".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://prism:change-me@localhost:5432/prism"
    redis_url: str = "redis://localhost:6379/0"
    admin_token: str = "change-me-admin-token"
    provider_alpha_url: str = "http://localhost:9001/v1"
    provider_beta_url: str = "http://localhost:9002/v1"
    provider_alpha_key: str = "mock-key-alpha"
    provider_beta_key: str = "mock-key-beta"
    data_dir: Path = REPO / "data"


settings = Settings()
