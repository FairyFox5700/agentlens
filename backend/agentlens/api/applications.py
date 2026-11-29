from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.apps.registry import ADAPTER_TYPES
from agentlens.errors import ApiError, conflict, not_found
from agentlens.models import Application, ApplicationVersion
from agentlens.schemas import ApplicationCreate, AppVersionSpec
from agentlens.security import Principal, audit, get_session, require_principal

router = APIRouter(prefix="/api/applications", tags=["applications"])


def _check_adapter(adapter: str, app_type: str) -> None:
    if adapter not in ADAPTER_TYPES:
        raise ApiError(422, "unknown_adapter", f"unknown adapter {adapter!r}")
    if ADAPTER_TYPES[adapter] != app_type:
        raise ApiError(422, "adapter_mismatch", f"adapter {adapter!r} is for {ADAPTER_TYPES[adapter]!r} applications")


def _version_out(v: ApplicationVersion) -> dict:
    return {"id": v.id, "label": v.label, "adapter": v.adapter, "model": v.model, "prompt_version": v.prompt_version,
            "params": v.params, "created_at": v.created_at}


def _out(s: Session, a: Application) -> dict:
    vs = s.scalars(select(ApplicationVersion).where(ApplicationVersion.application_id == a.id)
                   .order_by(ApplicationVersion.created_at, ApplicationVersion.label)).all()
    return {"id": a.id, "name": a.name, "application_type": a.application_type, "description": a.description,
            "source": a.source, "created_at": a.created_at, "versions": [_version_out(v) for v in vs]}


@router.post("", status_code=201)
def create(body: ApplicationCreate, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    if s.scalar(select(Application).where(Application.org_id == p.org_id, Application.name == body.name)):
        raise conflict(f"application {body.name!r} already exists")
    a = Application(org_id=p.org_id, name=body.name, application_type=body.application_type,
                    description=body.description, source=body.source)
    s.add(a)
    s.flush()
    if body.version:
        _check_adapter(body.version.adapter, a.application_type)
        s.add(ApplicationVersion(application_id=a.id, **body.version.model_dump()))
    audit(s, p, "application.create", "application", a.id)
    s.commit()
    return _out(s, a)


@router.get("")
def list_apps(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), p: Principal = Depends(require_principal),
              s: Session = Depends(get_session)):
    q = select(Application).where(Application.org_id == p.org_id)
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = s.scalars(q.order_by(Application.created_at.desc(), Application.id).limit(limit).offset(offset)).all()
    return {"items": [_out(s, a) for a in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{app_id}")
def get(app_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    a = s.scalar(select(Application).where(Application.id == app_id, Application.org_id == p.org_id))
    if a is None:
        raise not_found("application")
    return _out(s, a)


@router.post("/{app_id}/versions", status_code=201)
def add_version(app_id: str, body: AppVersionSpec, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    a = s.scalar(select(Application).where(Application.id == app_id, Application.org_id == p.org_id))
    if a is None:
        raise not_found("application")
    _check_adapter(body.adapter, a.application_type)
    if s.scalar(select(ApplicationVersion).where(ApplicationVersion.application_id == a.id, ApplicationVersion.label == body.label)):
        raise conflict(f"version {body.label!r} already exists")
    v = ApplicationVersion(application_id=a.id, **body.model_dump())
    s.add(v)
    s.flush()
    audit(s, p, "application.version", "application", a.id, label=body.label)
    s.commit()
    return _version_out(v)
