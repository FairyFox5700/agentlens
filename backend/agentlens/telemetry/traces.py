"""Trace/span normalization, persistence (shared by OTLP ingest and experiment runs), and queries."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.models import EvaluationResult, Experiment, Span, Trace
from agentlens.privacy import sanitize_attributes

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_HEX16 = re.compile(r"^[0-9a-f]{16}$")

OP_KIND = {
    "chat": "llm", "text_completion": "llm", "generate_content": "llm", "embeddings": "embedding",
    "execute_tool": "tool", "invoke_agent": "agent", "create_agent": "agent", "retrieval": "retriever",
    "invoke_workflow": "workflow", "human_approval": "human_approval",
}
VALID_KINDS = {"llm", "retriever", "tool", "agent", "workflow", "embedding", "human_approval", "other"}


class SpanRejected(ValueError):
    pass


@dataclass
class NormSpan:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    start: datetime
    end: datetime
    status: str = "ok"  # ok | error | unset
    status_message: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    resource: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- OTLP JSON parsing
def _anyvalue(v: dict[str, Any]) -> Any:
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "arrayValue" in v:
        return [_anyvalue(x) for x in v["arrayValue"].get("values", [])]
    if "kvlistValue" in v:
        return {kv["key"]: _anyvalue(kv.get("value", {})) for kv in v["kvlistValue"].get("values", [])}
    return None


def attrs_to_dict(attrs: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {a["key"]: _anyvalue(a.get("value", {})) for a in (attrs or []) if isinstance(a, dict) and "key" in a}


def _ns_to_dt(v: Any) -> datetime:
    try:
        ns = int(v)
    except (TypeError, ValueError) as e:
        raise SpanRejected("invalid timestamp") from e
    if ns <= 0:
        raise SpanRejected("timestamp must be positive unix nanoseconds")
    return datetime.fromtimestamp(ns // 1_000_000_000, UTC) + timedelta(microseconds=(ns % 1_000_000_000) // 1000)


def _status(s: dict[str, Any] | None) -> tuple[str, str | None]:
    code = (s or {}).get("code", 0)
    msg = (s or {}).get("message")
    if code in (2, "STATUS_CODE_ERROR", "ERROR"):
        return "error", msg
    if code in (1, "STATUS_CODE_OK", "OK"):
        return "ok", msg
    return "unset", msg


def parse_otlp(body: Any) -> tuple[list[NormSpan], list[dict[str, Any]], int]:
    """Return (valid spans, rejection list, total spans seen). Raises ValueError for an unsupported body."""
    if not isinstance(body, dict) or not isinstance(body.get("resourceSpans"), list):
        raise ValueError("body must be OTLP/HTTP JSON with a 'resourceSpans' array")
    out: list[NormSpan] = []
    rejected: list[dict[str, Any]] = []
    total = 0
    for rs in body["resourceSpans"]:
        resource = attrs_to_dict((rs.get("resource") or {}).get("attributes"))
        for ss in rs.get("scopeSpans", rs.get("instrumentationLibrarySpans", [])) or []:
            for sp in ss.get("spans", []) or []:
                total += 1
                sid = str(sp.get("spanId", ""))
                try:
                    tid = str(sp.get("traceId", "")).lower()
                    sid = sid.lower()
                    if not _HEX32.match(tid):
                        raise SpanRejected("traceId must be 32 lowercase hex characters")
                    if not _HEX16.match(sid) or sid == "0" * 16:
                        raise SpanRejected("spanId must be 16 lowercase hex characters")
                    parent = str(sp.get("parentSpanId") or "").lower() or None
                    if parent and not _HEX16.match(parent):
                        raise SpanRejected("parentSpanId must be 16 hex characters")
                    start, end = _ns_to_dt(sp.get("startTimeUnixNano")), _ns_to_dt(sp.get("endTimeUnixNano"))
                    if end < start:
                        raise SpanRejected("end time is before start time")
                    status, msg = _status(sp.get("status"))
                    events = []
                    for ev in sp.get("events", []) or []:
                        events.append({"name": ev.get("name", ""),
                                       "time": _ns_to_dt(ev["timeUnixNano"]).isoformat() if ev.get("timeUnixNano") else None,
                                       "attributes": attrs_to_dict(ev.get("attributes"))})
                    out.append(NormSpan(tid, sid, parent, str(sp.get("name", "")), start, end, status, msg,
                                        attrs_to_dict(sp.get("attributes")), events, resource))
                except SpanRejected as e:
                    rejected.append({"span_id": sid, "message": str(e)})
    return out, rejected, total


# --------------------------------------------------------------------------- persistence
def derive_kind(attrs: dict[str, Any]) -> str:
    k = attrs.get("agentlens.span.kind")
    if k in VALID_KINDS:
        return str(k)
    return OP_KIND.get(str(attrs.get("gen_ai.operation.name", "")), "other")


def _int(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _ms(a: datetime, b: datetime) -> float:
    return round((b - a).total_seconds() * 1000.0, 3)


def store_spans(session: Session, org_id: str, spans: list[NormSpan], *, capture_content: bool,
                extra_patterns: list[str] | None = None, origin: str = "ingest", source: str = "live",
                experiment_id: str | None = None, case_id: str | None = None) -> dict[str, int]:
    stats: dict[str, int] = {"redactions": 0, "content_dropped": 0}
    by_trace: dict[str, list[NormSpan]] = {}
    for s in spans:
        by_trace.setdefault(s.trace_id, []).append(s)
    for tid, group in by_trace.items():
        trace = session.scalar(select(Trace).where(Trace.org_id == org_id, Trace.trace_id == tid))
        if trace is None:
            first = min(group, key=lambda x: x.start)
            trace = Trace(org_id=org_id, trace_id=tid, start_time=first.start, end_time=max(g.end for g in group),
                          origin=origin, source=source, experiment_id=experiment_id, case_id=case_id)
            session.add(trace)
            session.flush()
        existing = {sp.span_id: sp for sp in session.scalars(select(Span).where(Span.trace_pk == trace.id)).all()}
        for s in group:
            attrs, dropped = sanitize_attributes({**{k: v for k, v in s.resource.items() if k.startswith("agentlens.")},
                                                  **s.attributes}, capture_content, extra_patterns, stats)
            stats["content_dropped"] += len(dropped)
            events = []
            for ev in s.events:
                eattrs, edropped = sanitize_attributes(ev.get("attributes", {}), capture_content, extra_patterns, stats)
                stats["content_dropped"] += len(edropped)
                events.append({"name": ev.get("name"), "time": ev.get("time"), "attributes": eattrs})
            msg = s.status_message
            if msg:
                from agentlens.privacy import redact_text
                msg = redact_text(msg, extra_patterns, stats)
            row = existing.get(s.span_id) or Span(trace_pk=trace.id, span_id=s.span_id)
            row.parent_span_id = s.parent_span_id
            row.name = s.name[:300]
            row.kind = derive_kind({**s.resource, **s.attributes})
            row.operation = _str(s.attributes.get("gen_ai.operation.name"))
            row.agent_name = _str(s.attributes.get("gen_ai.agent.name"))
            row.tool_name = _str(s.attributes.get("gen_ai.tool.name"))
            row.model_provider = _str(s.attributes.get("gen_ai.provider.name") or s.attributes.get("gen_ai.system"))
            row.model_name = _str(s.attributes.get("gen_ai.request.model") or s.attributes.get("gen_ai.response.model"))
            row.start_time, row.end_time = s.start, s.end
            row.duration_ms = _ms(s.start, s.end)
            row.status = s.status
            row.error_type = _str(s.attributes.get("error.type"))
            row.status_message = msg
            row.input_tokens = _int(s.attributes.get("gen_ai.usage.input_tokens"))
            row.output_tokens = _int(s.attributes.get("gen_ai.usage.output_tokens"))
            row.retry_count = _int(s.attributes.get("agentlens.retry_count"))
            cost = s.attributes.get("agentlens.cost_usd")
            row.cost_estimate = float(cost) if isinstance(cost, (int, float)) else None
            row.attributes = attrs
            row.events = events
            if row.span_id not in existing:
                session.add(row)
                existing[row.span_id] = row
            row._app = _str(s.attributes.get("agentlens.application_id") or s.resource.get("agentlens.application_id")  # type: ignore[attr-defined]
                            or s.resource.get("service.name"))
            row._wf = _str(s.attributes.get("agentlens.workflow_id") or s.resource.get("agentlens.workflow_id"))  # type: ignore[attr-defined]
            row._src = _str(s.resource.get("agentlens.source"))  # type: ignore[attr-defined]
        session.flush()
        _recompute(session, trace, list(existing.values()))
        if origin == "ingest":
            marked = next((getattr(r, "_src", None) for r in existing.values() if getattr(r, "_src", None)), None)
            if marked in ("seeded_demo", "live"):
                trace.source = marked
    session.flush()
    return stats


def _str(v: Any) -> str | None:
    return None if v is None else str(v)


def _recompute(session: Session, trace: Trace, rows: list[Span]) -> None:
    rows_sorted = sorted(rows, key=lambda r: (r.start_time, r.parent_span_id is not None, r.span_id))
    ids = {r.span_id for r in rows}
    roots = [r for r in rows_sorted if r.parent_span_id is None or r.parent_span_id not in ids]
    root = next((r for r in roots if r.parent_span_id is None), roots[0] if roots else rows_sorted[0])
    trace.name = root.name
    trace.start_time = min(r.start_time for r in rows)
    trace.end_time = max(r.end_time for r in rows)
    trace.duration_ms = _ms(trace.start_time, trace.end_time)
    trace.span_count = len(rows)
    trace.error_count = sum(1 for r in rows if r.status == "error")
    trace.status = "error" if trace.error_count else "ok"
    trace.input_tokens = sum(r.input_tokens for r in rows)
    trace.output_tokens = sum(r.output_tokens for r in rows)
    app = getattr(root, "_app", None) or next((getattr(r, "_app", None) for r in rows_sorted if getattr(r, "_app", None)), None)
    wf = next((getattr(r, "_wf", None) for r in rows_sorted if getattr(r, "_wf", None)), None)
    if app:
        trace.application_id = app
    if wf:
        trace.workflow_id = wf


# --------------------------------------------------------------------------- serialization / query
def span_out(sp: Span, trace_start: datetime) -> dict[str, Any]:
    return {"span_id": sp.span_id, "parent_span_id": sp.parent_span_id, "name": sp.name, "kind": sp.kind,
            "operation": sp.operation, "agent_name": sp.agent_name, "tool_name": sp.tool_name,
            "model_provider": sp.model_provider, "model_name": sp.model_name, "start_time": sp.start_time,
            "end_time": sp.end_time, "start_offset_ms": _ms(trace_start, sp.start_time), "duration_ms": sp.duration_ms,
            "status": sp.status, "error_type": sp.error_type, "status_message": sp.status_message,
            "input_tokens": sp.input_tokens, "output_tokens": sp.output_tokens, "retry_count": sp.retry_count,
            "cost_estimate": sp.cost_estimate, "attributes": sp.attributes, "events": sp.events}


def trace_out(t: Trace) -> dict[str, Any]:
    return {"trace_id": t.trace_id, "application_id": t.application_id, "workflow_id": t.workflow_id,
            "experiment_id": t.experiment_id, "case_id": t.case_id, "name": t.name, "status": t.status,
            "start_time": t.start_time, "end_time": t.end_time, "duration_ms": t.duration_ms,
            "span_count": t.span_count, "error_count": t.error_count, "input_tokens": t.input_tokens,
            "output_tokens": t.output_tokens, "origin": t.origin, "source": t.source}


def ordered_spans(session: Session, t: Trace) -> list[Span]:
    rows = session.scalars(select(Span).where(Span.trace_pk == t.id)).all()
    return sorted(rows, key=lambda r: (r.start_time, r.parent_span_id is not None, r.span_id))


def root_cause(spans: list[Span]) -> dict[str, Any] | None:
    errs = [s for s in spans if s.status == "error"]
    if not errs:
        return None
    err_parents = {s.parent_span_id for s in errs}
    leaves = [s for s in errs if s.span_id not in err_parents] or errs
    cause = min(leaves, key=lambda s: (s.start_time, s.span_id))
    by_id = {s.span_id: s for s in spans}
    agent: str | None = None
    cur: Span | None = cause
    guard = 0
    while cur is not None and guard < 100:
        if cur.agent_name:
            agent = cur.agent_name
            break
        cur = by_id.get(cur.parent_span_id) if cur.parent_span_id else None
        guard += 1
    return {"span_id": cause.span_id, "name": cause.name, "kind": cause.kind, "operation": cause.operation,
            "tool_name": cause.tool_name, "agent_name": agent, "error_type": cause.error_type,
            "status_message": cause.status_message}


def evaluation_link(session: Session, org_id: str, trace_id: str) -> dict[str, Any] | None:
    row = session.execute(
        select(EvaluationResult, Experiment).join(Experiment, Experiment.id == EvaluationResult.experiment_id)
        .where(EvaluationResult.trace_id == trace_id, Experiment.org_id == org_id)).first()
    if row is None:
        return None
    r, e = row
    compact = {k: {"score": v.get("score"), "passed": v.get("passed")} for k, v in (r.scores or {}).items()}
    return {"experiment_id": e.id, "experiment_name": e.name, "case_id": r.case_id, "passed": r.passed,
            "status": r.status, "scores": compact}


def delete_traces(session: Session, trace_rows: list[Trace]) -> None:
    for t in trace_rows:
        for sp in session.scalars(select(Span).where(Span.trace_pk == t.id)).all():
            session.delete(sp)
        session.delete(t)
    session.flush()


def deterministic_ids(experiment_id: str, case_id: str, n_spans: int) -> tuple[str, list[str]]:
    tid = hashlib.sha256(f"{experiment_id}|{case_id}".encode()).hexdigest()[:32]
    return tid, [hashlib.sha256(f"{tid}|{i}".encode()).hexdigest()[:16] for i in range(n_spans)]


def count_traces(session: Session, org_id: str) -> int:
    return session.scalar(select(func.count()).select_from(Trace).where(Trace.org_id == org_id)) or 0
