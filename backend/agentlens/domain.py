"""Core value objects shared by metrics, applications under test and the runner."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ApplicationType = Literal["llm", "rag", "agent"]


class TestCaseData(BaseModel):
    """One evaluation case. Mirrors the brief's test-case schema."""

    __test__ = False  # not a pytest class

    id: str
    input: dict[str, Any] = Field(default_factory=dict)
    expected_output: dict[str, Any] = Field(default_factory=dict)
    expected_documents: list[str] = Field(default_factory=list)
    expected_tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class RetrievedDoc(BaseModel):
    id: str
    text: str = ""
    score: float | None = None


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: Literal["ok", "error"] = "ok"
    error: str | None = None
    result: Any = None
    approved: bool | None = None  # only meaningful for approval-request calls
    duration_ms: int = 0


class Step(BaseModel):
    """A unit of work inside one application execution; becomes a span."""

    kind: Literal["llm", "retriever", "tool", "agent", "workflow", "embedding", "human_approval", "other"]
    name: str
    start_offset_ms: int = 0
    duration_ms: int = 0
    status: Literal["ok", "error"] = "ok"
    error: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    parent: int | None = None  # index into steps; None = child of the root span


class AppResult(BaseModel):
    output: dict[str, Any] = Field(default_factory=dict)
    retrieved: list[RetrievedDoc] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    status: Literal["ok", "error", "timeout"] = "ok"
    error: str | None = None
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    model_calls: int = 0
    retries: int = 0
