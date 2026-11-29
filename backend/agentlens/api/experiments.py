from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.errors import ApiError, conflict
from agentlens.models import EvaluationResult, Experiment
from agentlens.runner.executor import purge_experiment_failures
from agentlens.schemas import ExperimentCreate
from agentlens.security import Principal, audit, get_session, require_principal
from agentlens.services import dispatch
from agentlens.services import experiments as svc
from agentlens.services import regressions as reg_svc

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


@router.post("", status_code=201)
def create(body: ExperimentCreate, request: Request, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    e = svc.create_experiment(s, request.app.state.settings, p.org_id, body)
    audit(s, p, "experiment.create", "experiment", e.id, config_hash=e.config_hash)
    s.commit()
    return svc.experiment_out(s, e)


@router.get("")
def list_experiments(status: str | None = None, application_type: str | None = None, dataset_id: str | None = None,
                     limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                     p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    q = select(Experiment).where(Experiment.org_id == p.org_id)
    if status:
        q = q.where(Experiment.status == status)
    if application_type:
        q = q.where(Experiment.application_type == application_type)
    if dataset_id:
        q = q.where(Experiment.dataset_id == dataset_id)
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = s.scalars(q.order_by(Experiment.created_at.desc(), Experiment.id).limit(limit).offset(offset)).all()
    return {"items": [svc.experiment_out(s, e) for e in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{experiment_id}")
def get(experiment_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    return svc.experiment_out(s, svc.get_experiment(s, p.org_id, experiment_id))


@router.post("/{experiment_id}/run", status_code=202)
def run(experiment_id: str, request: Request, bg: BackgroundTasks, p: Principal = Depends(require_principal),
        s: Session = Depends(get_session)):
    e = svc.get_experiment(s, p.org_id, experiment_id)
    if e.status != "created":
        raise conflict(f"experiment is {e.status}; only 'created' experiments can be run", "invalid_state")
    dispatch.enqueue(request, s, e, bg)
    audit(s, p, "experiment.run", "experiment", e.id, mode=request.app.state.settings.execution_mode)
    s.commit()
    return {"id": e.id, "status": e.status, "execution_mode": request.app.state.settings.execution_mode}


@router.post("/{experiment_id}/retry-failed", status_code=202)
def retry_failed(experiment_id: str, request: Request, bg: BackgroundTasks, p: Principal = Depends(require_principal),
                 s: Session = Depends(get_session)):
    e = svc.get_experiment(s, p.org_id, experiment_id)
    if e.status != "completed":
        raise conflict(f"experiment is {e.status}; only completed experiments can retry failures", "invalid_state")
    if e.failed_cases == 0:
        raise conflict("no failed cases to retry", "nothing_to_retry")
    n = purge_experiment_failures(s, e)
    e.status, e.finished_at, e.results_digest = "created", None, None
    s.commit()
    dispatch.enqueue(request, s, e, bg)
    audit(s, p, "experiment.retry_failed", "experiment", e.id, retried=n)
    s.commit()
    return {"id": e.id, "status": e.status, "retrying_cases": n}


@router.post("/{experiment_id}/cancel")
def cancel(experiment_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    e = svc.get_experiment(s, p.org_id, experiment_id)
    if e.status in ("completed", "failed", "cancelled"):
        raise conflict(f"experiment is already {e.status}", "invalid_state")
    if e.status in ("created", "queued"):
        e.status, e.finished_at = "cancelled", datetime.now(UTC)
    else:
        e.cancel_requested = True  # running: the executor stops after the current batch and keeps partial results
    audit(s, p, "experiment.cancel", "experiment", e.id)
    s.commit()
    return {"id": e.id, "status": e.status, "cancel_requested": e.cancel_requested}


@router.get("/{experiment_id}/results")
def results(experiment_id: str, passed: bool | None = None, status: str | None = None,
            limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
            p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    e = svc.get_experiment(s, p.org_id, experiment_id)
    q = select(EvaluationResult).where(EvaluationResult.experiment_id == e.id)
    if passed is not None:
        q = q.where(EvaluationResult.passed.is_(passed))
    if status:
        q = q.where(EvaluationResult.status == status)
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = s.scalars(q.order_by(EvaluationResult.ord).limit(limit).offset(offset)).all()
    return {"items": [svc.result_out(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{experiment_id}/comparison")
def comparison(experiment_id: str, baseline_id: str | None = None, p: Principal = Depends(require_principal),
               s: Session = Depends(get_session)) -> dict[str, Any]:
    e = svc.get_experiment(s, p.org_id, experiment_id)
    if e.status != "completed":
        raise ApiError(409, "experiment_not_completed", f"experiment is {e.status}, must be completed")
    return reg_svc.compare(s, p.org_id, e, baseline_id)
