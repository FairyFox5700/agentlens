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


class CaseOut(CaseIn):
    pass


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


class DatasetOut(BaseModel):
    id: str
    name: str
    description: str
    application_type: str
    source: str
    latest_version: int
    case_count: int
    created_at: datetime


class VersionOut(BaseModel):
    id: str
    dataset_id: str
    version: int
    parent_version: int | None
    content_hash: str
    case_count: int
    note: str
    created_at: datetime
    deduplicated: bool = False


class Page(BaseModel):
    items: list[Any]
    total: int
    limit: int
    offset: int
