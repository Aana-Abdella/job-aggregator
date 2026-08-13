from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = (
        "postgresql+asyncpg://job_aggregator:job_aggregator@localhost:5432/job_aggregator"
    )
    redis_url: str | None = "redis://localhost:6379/0"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_admin_token: str | None = None
    api_public_rate_limit_per_minute: int = Field(default=120, ge=10, le=10_000)
    api_admin_rate_limit_per_minute: int = Field(default=60, ge=5, le=1000)
    api_trusted_proxies: frozenset[str] = frozenset()
    telegram_bot_token: str | None = None
    telegram_channel_id: int | str | None = None
    telegram_dry_run: bool = True
    telegram_bot_username: str | None = None
    telegram_admin_user_ids: frozenset[int] = frozenset()
    bot_search_page_size: int = Field(default=5, ge=1, le=10)
    bot_rate_limit_per_minute: int = Field(default=30, ge=5, le=300)
    bot_search_rate_limit_per_minute: int = Field(default=10, ge=2, le=60)
    alert_delivery_limit: int = Field(default=50, ge=1, le=200)
    alert_lease_seconds: int = Field(default=120, ge=30, le=900)
    alert_minimum_interval_minutes: int = Field(default=5, ge=0, le=1440)
    alert_max_attempts: int = Field(default=5, ge=1, le=20)
    match_weights: dict[str, int] = Field(
        default_factory=lambda: {
            "skills": 40,
            "role": 20,
            "experience": 15,
            "location": 10,
            "employment_type": 5,
            "freshness": 5,
            "other": 5,
        }
    )
    match_thresholds: dict[str, int] = Field(
        default_factory=lambda: {"excellent": 90, "good": 75, "possible": 60}
    )
    ai_provider: str = "disabled"
    ai_model: str | None = None
    minimum_quality_score: int = Field(default=55, ge=0, le=100)
    remote_only: bool = False
    max_job_age_days: int = Field(default=45, ge=1, le=365)
    collection_limit: int = Field(default=100, ge=1, le=1000)
    remotive_api_url: str = "https://remotive.com/api/remote-jobs"
    remotive_min_request_interval_seconds: int = Field(default=900, ge=60)
    scheduler_collection_interval_seconds: int = Field(default=1800, ge=60)
    scheduler_publish_interval_seconds: int = Field(default=15, ge=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
