from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.alerts import service as svc
from agentlens.errors import not_found
from agentlens.models import AlertEvent, AlertRule
from agentlens.schemas import AlertRuleCreate, EvaluateAlertsBody
from agentlens.security import Principal, audit, get_session, require_principal

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.post("/rules", status_code=201)
def create_rule(body: AlertRuleCreate, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    r = AlertRule(org_id=p.org_id, **body.model_dump())
    s.add(r)
    s.flush()
    audit(s, p, "alert_rule.create", "alert_rule", r.id)
    s.commit()
    return svc.rule_out(r)


@router.get("/rules")
def list_rules(p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    rows = s.scalars(select(AlertRule).where(AlertRule.org_id == p.org_id).order_by(AlertRule.created_at)).all()
    return {"items": [svc.rule_out(r) for r in rows], "total": len(rows), "limit": len(rows), "offset": 0}


@router.post("/evaluate")
def evaluate(body: EvaluateAlertsBody | None = None, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    return svc.evaluate_rules(s, p.org_id, body.now if body else None)


@router.get("")
def list_events(status: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    q = select(AlertEvent).where(AlertEvent.org_id == p.org_id)
    if status:
        q = q.where(AlertEvent.status == status)
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = s.scalars(q.order_by(AlertEvent.fired_at.desc(), AlertEvent.id).limit(limit).offset(offset)).all()
    return {"items": [svc.event_out(e) for e in rows], "total": total, "limit": limit, "offset": offset}


@router.post("/{event_id}/resolve")
def resolve(event_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    e = s.scalar(select(AlertEvent).where(AlertEvent.id == event_id, AlertEvent.org_id == p.org_id))
    if e is None:
        raise not_found("alert")
    e.status, e.resolved_at = "resolved", datetime.now(UTC)
    audit(s, p, "alert.resolve", "alert", e.id)
    s.commit()
    return svc.event_out(e)
