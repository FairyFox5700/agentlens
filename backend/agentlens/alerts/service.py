"""Alert rule evaluation over persisted data, in-app notification events, optional webhook delivery."""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.models import (
    AlertEvent,
    AlertRule,
    Experiment,
    ExperimentMetric,
    RegressionReport,
    Span,
    Trace,
)

WEBHOOK_TRANSPORT: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport
OPS = {">": lambda a, b: a > b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}


def _p95(vals: list[float]) -> float:
    s = sorted(vals)
    return s[max(1, math.ceil(0.95 * len(s))) - 1]


def measure(s: Session, rule: AlertRule, now: datetime) -> tuple[float | None, int, dict[str, str | None]]:
    """Return (value, samples, related ids) for the rule's metric inside its evaluation window."""
    since = now - timedelta(minutes=rule.window_minutes)
    org = rule.org_id
    rel: dict[str, str | None] = {"experiment": None, "trace": None}
    m = rule.metric
    if m.startswith("trace_") or m in ("tokens_per_trace",):
        traces = s.scalars(select(Trace).where(Trace.org_id == org, Trace.end_time >= since, Trace.end_time <= now)).all()
        n = len(traces)
        if n == 0:
            return None, 0, rel
        bad = next((t for t in traces if t.status == "error"), None)
        rel["trace"] = bad.trace_id if bad else None
        if m == "trace_error_rate":
            return sum(1 for t in traces if t.status == "error") / n, n, rel
        if m == "trace_p95_latency_ms":
            return _p95([t.duration_ms for t in traces]), n, rel
        return sum(t.input_tokens + t.output_tokens for t in traces) / n, n, rel
    if m == "tool_failure_rate":
        rows = s.execute(select(Span.status).join(Trace, Trace.id == Span.trace_pk)
                         .where(Trace.org_id == org, Span.kind == "tool", Span.end_time >= since,
                                Span.end_time <= now)).all()
        n = len(rows)
        return (sum(1 for r in rows if r[0] == "error") / n if n else None), n, rel
    if m == "regression_count":
        n = s.scalar(select(func.count()).select_from(RegressionReport).where(
            RegressionReport.org_id == org, RegressionReport.verdict == "regression",
            RegressionReport.created_at >= since, RegressionReport.created_at <= now)) or 0
        return float(n), n, rel
    name = {"experiment_pass_rate": "pass_rate", "experiment_hallucination_rate": "hallucination",
            "experiment_workflow_completion": "workflow_completion"}[m]
    rows2 = s.execute(select(ExperimentMetric.value, Experiment.id).join(Experiment, Experiment.id == ExperimentMetric.experiment_id)
                      .where(Experiment.org_id == org, ExperimentMetric.name == name, ExperimentMetric.value.is_not(None),
                             Experiment.status == "completed", Experiment.finished_at >= since,
                             Experiment.finished_at <= now)).all()
    if not rows2:
        return None, 0, rel
    vals = [float(r[0]) for r in rows2 if r[0] is not None]
    rel["experiment"] = rows2[-1][1]
    return sum(vals) / len(vals), len(vals), rel


def _notify(rule: AlertRule, ev: AlertEvent) -> str:
    if not rule.webhook_url:
        return "in_app_only"
    payload = {"event": "alert.fired", "alert_id": ev.id, "rule": rule.name, "metric": rule.metric,
               "severity": ev.severity, "value": ev.value, "threshold": ev.threshold, "samples": ev.samples,
               "fired_at": ev.fired_at.isoformat(), "message": ev.message}
    try:
        with httpx.Client(transport=WEBHOOK_TRANSPORT, timeout=5.0) as c:
            r = c.post(rule.webhook_url, json=payload)
        return "webhook_sent" if r.status_code < 300 else "webhook_failed"
    except httpx.HTTPError:
        return "webhook_failed"


def evaluate_rules(s: Session, org_id: str, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    out: list[dict[str, Any]] = []
    fired = 0
    for rule in s.scalars(select(AlertRule).where(AlertRule.org_id == org_id, AlertRule.enabled.is_(True)).order_by(AlertRule.created_at)):
        value, n, rel = measure(s, rule, now)
        entry: dict[str, Any] = {"rule_id": rule.id, "name": rule.name, "metric": rule.metric, "value": value, "samples": n}
        if value is None or n < rule.min_samples:
            entry["state"] = "insufficient_samples"
        elif not OPS[rule.operator](value, rule.threshold):
            entry["state"] = "ok"
        elif rule.last_fired_at and now < rule.last_fired_at + timedelta(minutes=rule.cooldown_minutes):
            entry["state"] = "cooldown"
        else:
            ev = AlertEvent(org_id=org_id, rule_id=rule.id, rule_name=rule.name, metric=rule.metric, severity=rule.severity,
                            value=value, threshold=rule.threshold, samples=n, fired_at=now,
                            message=f"{rule.metric} = {value:.4g} {rule.operator} {rule.threshold:g} over {n} samples",
                            related_experiment_id=rel["experiment"], related_trace_id=rel["trace"])
            s.add(ev)
            s.flush()
            ev.notification_status = _notify(rule, ev)
            rule.last_fired_at = now
            entry["state"] = "firing"
            fired += 1
        out.append(entry)
    s.commit()
    return {"evaluated_at": now.isoformat(), "fired": fired, "rules": out}


def rule_out(r: AlertRule) -> dict[str, Any]:
    return {"id": r.id, "name": r.name, "metric": r.metric, "operator": r.operator, "threshold": r.threshold,
            "window_minutes": r.window_minutes, "min_samples": r.min_samples, "severity": r.severity,
            "cooldown_minutes": r.cooldown_minutes, "webhook_configured": bool(r.webhook_url), "enabled": r.enabled,
            "notification_status": "webhook_configured" if r.webhook_url else "in_app_only",
            "last_fired_at": r.last_fired_at, "created_at": r.created_at}


def event_out(e: AlertEvent) -> dict[str, Any]:
    return {"id": e.id, "rule_id": e.rule_id, "rule_name": e.rule_name, "metric": e.metric, "severity": e.severity,
            "status": e.status, "value": e.value, "threshold": e.threshold, "samples": e.samples, "message": e.message,
            "notification_status": e.notification_status, "related_experiment_id": e.related_experiment_id,
            "related_trace_id": e.related_trace_id, "fired_at": e.fired_at, "resolved_at": e.resolved_at}
