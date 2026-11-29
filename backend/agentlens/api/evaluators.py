from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentlens.errors import ApiError, conflict
from agentlens.metrics.registry import default_registry
from agentlens.models import EvaluatorDefinition, Experiment, ExperimentMetric
from agentlens.schemas import EvaluatorCreate
from agentlens.security import Principal, audit, get_session, require_principal

router = APIRouter(tags=["evaluators"])


def _out(e: EvaluatorDefinition) -> dict:
    return {"id": e.id, "name": e.name, "description": e.description, "application_type": e.application_type,
            "metrics": e.metrics, "gate": e.gate, "params": e.params, "version": e.version, "created_at": e.created_at}


@router.post("/api/evaluators", status_code=201)
def create(body: EvaluatorCreate, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    for m in body.metrics + body.gate:
        try:
            metric = default_registry.get(m)
        except KeyError:
            raise ApiError(422, "unknown_metric", f"unknown metric {m!r}") from None
        if body.application_type not in metric.supported_application_types:
            raise ApiError(422, "metric_not_applicable", f"metric {m!r} does not support {body.application_type!r}")
    if s.scalar(select(EvaluatorDefinition).where(EvaluatorDefinition.org_id == p.org_id, EvaluatorDefinition.name == body.name)):
        raise conflict(f"evaluator {body.name!r} already exists")
    e = EvaluatorDefinition(org_id=p.org_id, **body.model_dump())
    s.add(e)
    s.flush()
    audit(s, p, "evaluator.create", "evaluator", e.id)
    s.commit()
    return _out(e)


@router.get("/api/evaluators")
def list_evaluators(p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    custom = s.scalars(select(EvaluatorDefinition).where(EvaluatorDefinition.org_id == p.org_id)
                       .order_by(EvaluatorDefinition.created_at)).all()
    return {"builtin": default_registry.describe(), "custom": [_out(c) for c in custom]}


@router.get("/api/metrics")
def metrics(experiment_id: str | None = None, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    """Persisted metric values (derived from stored results). Metric *definitions* are under /api/evaluators."""
    q = (select(ExperimentMetric, Experiment).join(Experiment, Experiment.id == ExperimentMetric.experiment_id)
         .where(Experiment.org_id == p.org_id))
    if experiment_id:
        q = q.where(Experiment.id == experiment_id)
    rows = s.execute(q.order_by(Experiment.created_at.desc(), ExperimentMetric.name)).all()
    return {"items": [{"experiment_id": e.id, "experiment_name": e.name, "name": m.name, "value": m.value, "n": m.n,
                       "direction": m.direction, "kind": m.kind, "source": e.source} for m, e in rows]}
