from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.models import Dataset, DatasetVersion, TestCase
from agentlens.schemas import DatasetCreate, DuplicateBody, ImportBody, VersionCreate
from agentlens.security import Principal, audit, get_session, require_principal
from agentlens.services import datasets as svc

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


@router.post("", status_code=201)
def create(body: DatasetCreate, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    ds, v = svc.create_dataset(s, p.org_id, name=body.name, description=body.description,
                               application_type=body.application_type, cases=body.cases, source=body.source,
                               note=body.note)
    audit(s, p, "dataset.create", "dataset", ds.id, version=v.version, content_hash=v.content_hash)
    s.commit()
    return svc.dataset_out(s, ds)


@router.get("")
def list_datasets(application_type: str | None = None, limit: int = Query(50, ge=1, le=200),
                  offset: int = Query(0, ge=0), p: Principal = Depends(require_principal),
                  s: Session = Depends(get_session)):
    q = select(Dataset).where(Dataset.org_id == p.org_id)
    if application_type:
        q = q.where(Dataset.application_type == application_type)
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = s.scalars(q.order_by(Dataset.created_at.desc(), Dataset.id).limit(limit).offset(offset)).all()
    return {"items": [svc.dataset_out(s, d) for d in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{dataset_id}")
def get(dataset_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    return svc.dataset_out(s, svc.get_dataset(s, p.org_id, dataset_id))


@router.get("/{dataset_id}/versions")
def versions(dataset_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    ds = svc.get_dataset(s, p.org_id, dataset_id)
    rows = s.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id)
                     .order_by(DatasetVersion.version)).all()
    return {"items": [svc.version_out(v) for v in rows], "total": len(rows), "limit": len(rows), "offset": 0}


@router.post("/{dataset_id}/versions", status_code=201)
def add_version(dataset_id: str, body: VersionCreate, response: Response, p: Principal = Depends(require_principal),
                s: Session = Depends(get_session)):
    ds = svc.get_dataset(s, p.org_id, dataset_id)
    v, dup = svc.add_version(s, ds, cases=body.cases, edits=body.edits, note=body.note)
    if not dup:
        audit(s, p, "dataset.version", "dataset", ds.id, version=v.version, content_hash=v.content_hash)
    s.commit()
    if dup:
        response.status_code = 200
    return svc.version_out(v, dup)


@router.post("/{dataset_id}/import", status_code=201)
def import_cases(dataset_id: str, body: ImportBody, response: Response, p: Principal = Depends(require_principal),
                 s: Session = Depends(get_session)):
    ds = svc.get_dataset(s, p.org_id, dataset_id)
    cases = svc.parse_import(body.format, body.content)
    v, dup = svc.add_version(s, ds, cases=cases, edits=None, note=body.note or f"import ({body.format})")
    if not dup:
        audit(s, p, "dataset.import", "dataset", ds.id, version=v.version, format=body.format)
    s.commit()
    if dup:
        response.status_code = 200
    return svc.version_out(v, dup)


@router.post("/{dataset_id}/duplicate", status_code=201)
def duplicate(dataset_id: str, body: DuplicateBody, p: Principal = Depends(require_principal),
              s: Session = Depends(get_session)):
    from agentlens.schemas import CaseIn
    ds = svc.get_dataset(s, p.org_id, dataset_id)
    v = svc.latest_version(s, ds)
    cases = [CaseIn(**c) for c in svc.version_cases(s, v)]
    new, nv = svc.create_dataset(s, p.org_id, name=body.name, description=body.description or ds.description,
                                 application_type=ds.application_type, cases=cases, source=ds.source,
                                 note=f"duplicated from {ds.name} v{v.version}")
    audit(s, p, "dataset.duplicate", "dataset", new.id, source_dataset=ds.id)
    s.commit()
    return svc.dataset_out(s, new)


@router.get("/{dataset_id}/versions/{version}/cases")
def cases(dataset_id: str, version: int, tag: str | None = None, limit: int = Query(100, ge=1, le=1000),
          offset: int = Query(0, ge=0), p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    ds = svc.get_dataset(s, p.org_id, dataset_id)
    v = svc.get_version(s, ds, version)
    rows = [svc.case_to_dict(r) for r in s.scalars(select(TestCase).where(TestCase.version_id == v.id)
                                                    .order_by(TestCase.ord)).all()]
    if tag:
        rows = [r for r in rows if tag in r["tags"]]
    return {"items": rows[offset:offset + limit], "total": len(rows), "limit": limit, "offset": offset}


@router.get("/{dataset_id}/versions/{version}/export")
def export(dataset_id: str, version: int, format: str = Query("json", pattern="^(json|jsonl)$"),
           p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    ds = svc.get_dataset(s, p.org_id, dataset_id)
    v = svc.get_version(s, ds, version)
    rows = svc.version_cases(s, v)
    if format == "jsonl":
        return PlainTextResponse("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                                 media_type="application/x-ndjson")
    return JSONResponse(jsonable_encoder({"dataset": {**svc.dataset_out(s, ds), "version": v.version, "content_hash": v.content_hash},
                         "cases": rows}))
