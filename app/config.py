"""Konfiguracja połączeń z bazami danych oraz ustawień aplikacji GearHub."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ROOT_ENV,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "gearhub"
    postgres_user: str = "gearhub"
    postgres_password: str = "gearhub_secret"

    mongo_host: str = "localhost"
    mongo_port: int = 27017
    mongo_db: str = "gearhub"
    mongo_user: str = "gearhub"
    mongo_password: str = "gearhub_secret"
    mongo_uri: str | None = None

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "gearhub_secret"

    app_host: str = "0.0.0.0"
    app_port: int = 8000
    outbox_poll_interval_seconds: int = 3
    use_mock_fallback: bool = True

    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def effective_mongo_uri(self) -> str:
        if self.mongo_uri:
            return self.mongo_uri
        return (
            f"mongodb://{self.mongo_user}:{self.mongo_password}"
            f"@{self.mongo_host}:{self.mongo_port}/{self.mongo_db}?authSource=admin"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
