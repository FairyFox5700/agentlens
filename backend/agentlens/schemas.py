"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ApplicationType = Literal["llm", "rag", "agent"]
Source = Literal["live", "seeded_demo"]


class CaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128)
    input: dict[str, Any] = Field(default_factory=dict)
    expected_output: dict[str, Any] = Field(default_factory=dict)
    expected_documents: list[str] = Field(default_factory=list)
    expected_tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    application_type: ApplicationType
    cases: list[CaseIn] = Field(min_length=1)
    source: Source = "live"
    note: str = ""


class Edits(BaseModel):
    upsert: list[CaseIn] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class VersionCreate(BaseModel):
    cases: list[CaseIn] | None = None
    edits: Edits | None = None
    note: str = ""


class ImportBody(BaseModel):
    format: Literal["json", "jsonl"]
    content: str
    note: str = ""


class DuplicateBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class AppVersionSpec(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    adapter: str
    model: str = ""
    prompt_version: str = ""
    params: dict[str, Any] = Field(default_factory=dict)


class ApplicationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    application_type: ApplicationType
    description: str = ""
    version: AppVersionSpec | None = None
    source: Source = "live"


class AppSpec(BaseModel):
    adapter: str
    label: str = ""
    model: str = ""
    prompt_version: str = ""
    params: dict[str, Any] = Field(default_factory=dict)


class EvalSpec(BaseModel):
    metrics: list[str] | None = None
    gate: list[str] | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class RunConfig(BaseModel):
    workers: int = Field(default=1, ge=1, le=32)
    timeout_ms: int = Field(default=30000, ge=1)
    max_retries: int = Field(default=1, ge=0, le=5)
    batch_size: int = Field(default=10, ge=1, le=200)


class ExperimentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    dataset_id: str
    dataset_version: int | None = Field(default=None, ge=1)
    application: AppSpec | None = None
    application_version_id: str | None = None
    evaluation: EvalSpec | None = None
    evaluator_id: str | None = None
    run_config: RunConfig = Field(default_factory=lambda: RunConfig())
    regression_policy: dict[str, Any] | None = None
    baseline_experiment_id: str | None = None
    seed: int = 0
    source: Source = "live"


class EvaluatorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    application_type: ApplicationType
    metrics: list[str] = Field(min_length=1)
    gate: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)


class AlertRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    metric: Literal["trace_error_rate", "trace_p95_latency_ms", "tokens_per_trace", "tool_failure_rate",
                    "experiment_pass_rate", "experiment_hallucination_rate", "experiment_workflow_completion",
                    "regression_count"]
    operator: Literal[">", "<", ">=", "<="]
    threshold: float
    window_minutes: int = Field(default=60 * 24, ge=1)
    min_samples: int = Field(default=1, ge=1)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    cooldown_minutes: int = Field(default=30, ge=0)
    webhook_url: str | None = Field(default=None, pattern=r"^https?://")


class EvaluateAlertsBody(BaseModel):
    now: datetime | None = None
