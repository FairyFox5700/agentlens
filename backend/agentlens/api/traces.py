from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.errors import ApiError, not_found
from agentlens.models import Span, Trace
from agentlens.security import Principal, audit, get_session, require_principal
from agentlens.telemetry import traces as tsvc

router = APIRouter(tags=["traces"])


def _get_trace(s: Session, org_id: str, trace_id: str) -> Trace:
    t = s.scalar(select(Trace).where(Trace.org_id == org_id, Trace.trace_id == trace_id.lower()))
    if t is None:
        raise not_found("trace")
    return t


@router.post("/v1/traces/ingest")
@router.post("/v1/traces")
def ingest(body: dict[str, Any], request: Request, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    """OTLP/HTTP JSON ingest. Content attributes are dropped unless capture_content is enabled; PII is redacted always."""
    settings = request.app.state.settings
    try:
        spans, rejected, total = tsvc.parse_otlp(body)
    except ValueError as e:
        raise ApiError(422, "validation_error", str(e)) from e
    if total > settings.max_ingest_spans:
        raise ApiError(413, "payload_too_large", f"batch has {total} spans; max is {settings.max_ingest_spans}")
    stats = tsvc.store_spans(s, p.org_id, spans, capture_content=settings.capture_content,
                             extra_patterns=settings.redact_extra_patterns, origin="ingest", source="live")
    audit(s, p, "trace.ingest", "trace", "batch", accepted=len(spans), rejected=len(rejected))
    s.commit()
    return {"accepted_spans": len(spans), "rejected_spans": len(rejected), "errors": rejected,
            "redactions": stats["redactions"], "content_attributes_dropped": stats["content_dropped"],
            "content_capture": settings.capture_content}


@router.get("/api/traces")
def list_traces(trace_id: str | None = None, application_id: str | None = None, agent: str | None = None,
                operation: str | None = None, status: str | None = None, experiment_id: str | None = None,
                min_duration_ms: float | None = Query(None, ge=0), since: datetime | None = None,
                until: datetime | None = None, origin: str | None = None,
                limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    q = select(Trace).where(Trace.org_id == p.org_id)
    if trace_id:
        q = q.where(Trace.trace_id == trace_id.lower())
    if application_id:
        q = q.where(Trace.application_id == application_id)
    if status:
        q = q.where(Trace.status == status)
    if experiment_id:
        q = q.where(Trace.experiment_id == experiment_id)
    if origin:
        q = q.where(Trace.origin == origin)
    if min_duration_ms is not None:
        q = q.where(Trace.duration_ms >= min_duration_ms)
    if since:
        q = q.where(Trace.end_time >= since)
    if until:
        q = q.where(Trace.start_time <= until)
    if agent:
        q = q.where(Trace.id.in_(select(Span.trace_pk).where(Span.agent_name == agent)))
    if operation:
        q = q.where(Trace.id.in_(select(Span.trace_pk).where(Span.operation == operation)))
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = s.scalars(q.order_by(Trace.start_time.desc(), Trace.trace_id).limit(limit).offset(offset)).all()
    return {"items": [tsvc.trace_out(t) for t in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/api/traces/{trace_id}")
def get_trace(trace_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    t = _get_trace(s, p.org_id, trace_id)
    spans = tsvc.ordered_spans(s, t)
    out = tsvc.trace_out(t)
    out["spans"] = [tsvc.span_out(sp, t.start_time) for sp in spans]
    out["root_cause"] = tsvc.root_cause(spans)
    out["evaluation"] = tsvc.evaluation_link(s, p.org_id, t.trace_id)
    return out


@router.get("/api/traces/{trace_id}/spans")
def get_spans(trace_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    t = _get_trace(s, p.org_id, trace_id)
    spans = [tsvc.span_out(sp, t.start_time) for sp in tsvc.ordered_spans(s, t)]
    return {"items": spans, "total": len(spans), "limit": len(spans), "offset": 0}
