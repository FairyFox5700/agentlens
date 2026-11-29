"""Runtime configuration (env prefix AGENTLENS_)."""
from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTLENS_", env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "sqlite:///./agentlens.db"
    # inline  : experiments execute in-process (FastAPI background task). No Redis/Docker needed.
    # celery  : experiments are enqueued to Celery (Redis broker) and executed by `celery worker`.
    # manual  : experiments are only queued; something else (tests) executes them.
    execution_mode: Literal["inline", "celery", "manual"] = "inline"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"])
    bootstrap_org: str | None = "demo"
    bootstrap_api_key: str | None = None  # set to create/ensure a known key for the bootstrap org at startup
    # Privacy: content capture is OFF by default. When enabled, PII is still redacted.
    capture_content: bool = False
    redact_extra_patterns: list[str] = Field(default_factory=list)
    retention_days: int = 30
    # Pricing is configuration only (USD per 1k tokens); nothing is hardcoded.
    # Example: {"mock-llm": {"input_per_1k": 0.001, "output_per_1k": 0.002}}
    pricing: dict[str, dict[str, float]] = Field(default_factory=dict)
    max_ingest_spans: int = 5000
    agentflow_base_url: str | None = None
    celery_eager: bool = False  # run Celery tasks in-process (tests / Redis-less rehearsal of the production code path)
    metrics_endpoint_enabled: bool = True

    @property
    def broker(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url
