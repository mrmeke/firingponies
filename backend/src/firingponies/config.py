from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every variable is prefixed ``FP_``."""

    model_config = SettingsConfigDict(env_prefix="FP_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://fp:fp@localhost:5432/firingponies"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = Path("data")

    # Writes require this key when set. Leave empty only on a machine nobody else can reach.
    api_key: str = ""

    # Pin "now" to a past moment to replay historical cards. Empty means real time.
    replay_at: datetime | None = None

    # Comma-separated provider keys.
    enabled_providers: str = ""
    # Providers whose licence status is "caution" stay off until named here.
    acknowledged_providers: str = ""

    # Comma-separated RSS/Atom URLs. Read each publisher's terms first. "official|" marks a track,
    # regulator or racing-office feed, e.g. "official|https://example.org/feed".
    news_feeds: str = ""
    csv_bundle_dir: Path | None = None

    # Free key from data.go.kr. SecretStr keeps it out of logs and error messages.
    kra_api_key: SecretStr | None = Field(None, validation_alias=AliasChoices("KRA_API_KEY", "FP_KRA_API_KEY"))

    http_user_agent: str = "firingponies-research/0.1"
    decision_minutes_before_post: int = 10
    default_win_takeout: float = 0.17

    @field_validator("replay_at", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        return None if v in ("", None) else v

    @field_validator("csv_bundle_dir", mode="before")
    @classmethod
    def _blank_dir(cls, v):
        return None if v in ("", None) else v

    @staticmethod
    def _split(value: str) -> list[str]:
        return [x.strip() for x in value.split(",") if x.strip()]

    @property
    def enabled(self) -> list[str]:
        return self._split(self.enabled_providers)

    @property
    def acknowledged(self) -> list[str]:
        return self._split(self.acknowledged_providers)

    @property
    def feeds(self) -> list[str]:
        return self._split(self.news_feeds)


@lru_cache
def get_settings() -> Settings:
    return Settings()
