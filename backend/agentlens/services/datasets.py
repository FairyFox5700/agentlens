"""Dataset service: immutable, content-addressed versions."""
from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.canonical import sha256_hex
from agentlens.errors import ApiError, conflict, not_found
from agentlens.models import Dataset, DatasetVersion, TestCase
from agentlens.schemas import CaseIn

MAX_CASES = 5000


def case_to_dict(c: TestCase) -> dict[str, Any]:
    return {"id": c.case_id, "input": c.input, "expected_output": c.expected_output,
            "expected_documents": c.expected_documents, "expected_tool_calls": c.expected_tool_calls,
            "metadata": c.case_metadata, "tags": c.tags}


def _validate_cases(cases: list[CaseIn]) -> list[dict[str, Any]]:
    if not cases:
        raise ApiError(422, "validation_error", "dataset needs at least one case")
    if len(cases) > MAX_CASES:
        raise ApiError(422, "validation_error", f"too many cases (max {MAX_CASES})")
    seen: set[str] = set()
    for c in cases:
        if c.id in seen:
            raise ApiError(422, "validation_error", f"duplicate case id {c.id!r}",
                           [{"loc": ["cases"], "message": f"duplicate case id {c.id!r}", "type": "duplicate"}])
        seen.add(c.id)
    return [c.model_dump() for c in cases]


def content_hash(cases: list[dict[str, Any]]) -> str:
    return sha256_hex(cases)


def get_dataset(s: Session, org_id: str, dataset_id: str) -> Dataset:
    ds = s.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.org_id == org_id))
    if ds is None:
        raise not_found("dataset")
    return ds


def get_version(s: Session, ds: Dataset, version: int) -> DatasetVersion:
    v = s.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id, DatasetVersion.version == version))
    if v is None:
        raise not_found("dataset version")
    return v


def latest_version(s: Session, ds: Dataset) -> DatasetVersion:
    v = s.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id).order_by(DatasetVersion.version.desc()))
    assert v is not None
    return v


def version_cases(s: Session, v: DatasetVersion) -> list[dict[str, Any]]:
    rows = s.scalars(select(TestCase).where(TestCase.version_id == v.id).order_by(TestCase.ord)).all()
    return [case_to_dict(r) for r in rows]


def _insert_version(s: Session, ds: Dataset, cases: list[dict[str, Any]], note: str) -> tuple[DatasetVersion, bool]:
    h = content_hash(cases)
    existing = s.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id, DatasetVersion.content_hash == h))
    if existing is not None:
        return existing, True
    last = s.scalar(select(func.max(DatasetVersion.version)).where(DatasetVersion.dataset_id == ds.id))
    v = DatasetVersion(dataset_id=ds.id, version=(last or 0) + 1, parent_version=last, content_hash=h,
                       case_count=len(cases), note=note)
    s.add(v)
    s.flush()
    for i, c in enumerate(cases):
        s.add(TestCase(version_id=v.id, ord=i, case_id=c["id"], input=c["input"], expected_output=c["expected_output"],
                       expected_documents=c["expected_documents"], expected_tool_calls=c["expected_tool_calls"],
                       case_metadata=c["metadata"], tags=c["tags"]))
    s.flush()
    return v, False


def create_dataset(s: Session, org_id: str, *, name: str, description: str, application_type: str,
                   cases: list[CaseIn], source: str, note: str) -> tuple[Dataset, DatasetVersion]:
    if s.scalar(select(Dataset).where(Dataset.org_id == org_id, Dataset.name == name)):
        raise conflict(f"dataset named {name!r} already exists")
    data = _validate_cases(cases)
    ds = Dataset(org_id=org_id, name=name, description=description, application_type=application_type, source=source)
    s.add(ds)
    s.flush()
    v, _ = _insert_version(s, ds, data, note or "initial version")
    return ds, v


def add_version(s: Session, ds: Dataset, *, cases: list[CaseIn] | None, edits: Any, note: str) -> tuple[DatasetVersion, bool]:
    if (cases is None) == (edits is None):
        raise ApiError(422, "validation_error", "provide exactly one of 'cases' or 'edits'")
    if cases is not None:
        data = _validate_cases(cases)
    else:
        current = {c["id"]: c for c in version_cases(s, latest_version(s, ds))}
        for rid in edits.remove:
            if rid not in current:
                raise ApiError(422, "validation_error", f"cannot remove unknown case {rid!r}")
            del current[rid]
        for c in edits.upsert:
            current[c.id] = c.model_dump()
        data = _validate_cases([CaseIn(**c) for c in current.values()])
    return _insert_version(s, ds, data, note)


def parse_import(fmt: str, content: str) -> list[CaseIn]:
    errors: list[dict[str, Any]] = []
    cases: list[CaseIn] = []
    if fmt == "jsonl":
        for n, line in enumerate(content.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                cases.append(CaseIn(**json.loads(line)))
            except (json.JSONDecodeError, ValidationError, TypeError) as e:
                errors.append({"line": n, "message": str(e).splitlines()[0][:200]})
    else:
        try:
            raw = json.loads(content)
        except json.JSONDecodeError as e:
            raise ApiError(422, "validation_error", "invalid JSON", [{"line": e.lineno, "message": e.msg}]) from e
        if isinstance(raw, dict) and "cases" in raw:
            raw = raw["cases"]
        if not isinstance(raw, list):
            raise ApiError(422, "validation_error", "JSON import must be an array of cases or {\"cases\": [...]}")
        for n, item in enumerate(raw, start=1):
            try:
                cases.append(CaseIn(**item))
            except (ValidationError, TypeError) as e:
                errors.append({"line": n, "message": str(e).splitlines()[0][:200]})
    if errors:
        raise ApiError(422, "validation_error", f"{len(errors)} invalid record(s); nothing imported", errors)
    return cases


def dataset_out(s: Session, ds: Dataset) -> dict[str, Any]:
    v = latest_version(s, ds)
    return {"id": ds.id, "name": ds.name, "description": ds.description, "application_type": ds.application_type,
            "source": ds.source, "latest_version": v.version, "case_count": v.case_count,
            "created_at": ds.created_at}


def version_out(v: DatasetVersion, deduplicated: bool = False) -> dict[str, Any]:
    return {"id": v.id, "dataset_id": v.dataset_id, "version": v.version, "parent_version": v.parent_version,
            "content_hash": v.content_hash, "case_count": v.case_count, "note": v.note, "created_at": v.created_at,
            "deduplicated": deduplicated}
