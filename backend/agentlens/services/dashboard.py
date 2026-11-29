"""Dashboard summary: every number is an aggregate over persisted rows; nothing is hardcoded."""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.models import (
    AlertEvent,
    Application,
    Dataset,
    Experiment,
    ExperimentMetric,
    RegressionReport,
    Span,
    Trace,
)


def _avg(vals: list[float]) -> float | None:
    return sum(vals) / len(vals) if vals else None


def _pct(vals: list[float], p: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    return s[max(1, math.ceil(p / 100 * len(s))) - 1]


def summary(s: Session, org_id: str, window_days: int | None, since: datetime | None) -> dict[str, Any]:
    now = datetime.now(UTC)
    start = since or (now - timedelta(days=window_days) if window_days else None)
    exps_q = select(Experiment).where(Experiment.org_id == org_id)
    tr_q = select(Trace).where(Trace.org_id == org_id)
    reg_q = select(RegressionReport).where(RegressionReport.org_id == org_id)
    if start:
        exps_q = exps_q.where(Experiment.created_at >= start)
        tr_q = tr_q.where(Trace.start_time >= start)
        reg_q = reg_q.where(RegressionReport.created_at >= start)
    exps = s.scalars(exps_q.order_by(Experiment.created_at.desc(), Experiment.id)).all()
    traces = s.scalars(tr_q).all()
    n_ds = s.scalar(select(func.count()).select_from(Dataset).where(Dataset.org_id == org_id)) or 0
    app_ids = {t.application_id for t in traces if t.application_id}
    registered_names = set(s.scalars(select(Application.name).where(Application.org_id == org_id)).all())
    exp_ids = [e.id for e in exps if e.status == "completed"]

    def metric_vals(name: str) -> list[float]:
        if not exp_ids:
            return []
        rows = s.execute(select(ExperimentMetric.value).where(ExperimentMetric.experiment_id.in_(exp_ids),
                                                              ExperimentMetric.name == name,
                                                              ExperimentMetric.value.is_not(None))).all()
        return [float(r[0]) for r in rows if r[0] is not None]

    quality = metric_vals("pass_rate")
    halluc = metric_vals("hallucination")
    cost = metric_vals("estimated_cost_usd")
    calls = metric_vals("model_calls")
    trace_pks = [t.id for t in traces if t.origin == "ingest"]
    ingest_llm = 0
    if trace_pks:
        ingest_llm = s.scalar(select(func.count()).select_from(Span).where(Span.trace_pk.in_(trace_pks), Span.kind == "llm")) or 0
    lat = [t.duration_ms for t in traces]
    errs = sum(1 for t in traces if t.status == "error")
    by_status: dict[str, int] = {}
    for e in exps:
        by_status[e.status] = by_status.get(e.status, 0) + 1
    regs = s.scalars(reg_q.order_by(RegressionReport.created_at.desc(), RegressionReport.id)).all()
    active_alerts = s.scalar(select(func.count()).select_from(AlertEvent).where(AlertEvent.org_id == org_id, AlertEvent.status == "active")) or 0
    breakdown = {"live": 0, "seeded_demo": 0}
    for row in list(exps) + list(traces):
        breakdown[row.source] = breakdown.get(row.source, 0) + 1
    trace_breakdown = {"live": 0, "seeded_demo": 0}
    for trace in traces:
        trace_breakdown[trace.source] = trace_breakdown.get(trace.source, 0) + 1
    total_rows = breakdown["live"] + breakdown["seeded_demo"]
    if total_rows == 0:
        data_source = "empty"
    elif breakdown["seeded_demo"] == 0:
        data_source = "live"
    elif breakdown["live"] == 0:
        data_source = "seeded_demo"
    else:
        data_source = "mixed"
    return {
        "generated_at": now.isoformat(), "window_start": start.isoformat() if start else None, "data_source": data_source,
        "source_breakdown": breakdown,
        "applications": len(app_ids | registered_names),
        "datasets": n_ds,
        "experiments": {"total": len(exps), "by_status": by_status},
        "avg_quality_score": _avg(quality), "hallucination_rate": _avg(halluc),
        "active_alerts": active_alerts, "llm_requests": int(sum(calls)) + ingest_llm,
        "estimated_cost_usd": sum(cost) if cost else None,
        "traces": {"total": len(traces), "source_breakdown": trace_breakdown,
                   "error_count": errs, "error_rate": (errs / len(traces)) if traces else None,
                   "p50_ms": _pct(lat, 50), "p95_ms": _pct(lat, 95), "p99_ms": _pct(lat, 99),
                   "total_tokens": sum(t.input_tokens + t.output_tokens for t in traces)},
        "regression_count": sum(1 for r in regs if r.verdict == "regression"),
        "recent_experiments": [{"id": e.id, "name": e.name, "status": e.status, "application_type": e.application_type,
                                "source": e.source, "created_at": e.created_at, "completed_cases": e.completed_cases,
                                "total_cases": e.total_cases} for e in exps[:8]],
        "recent_regressions": [{"id": r.id, "candidate_experiment_id": r.candidate_experiment_id,
                                "baseline_experiment_id": r.baseline_experiment_id, "verdict": r.verdict,
                                "severity": r.severity, "source": r.source, "created_at": r.created_at}
                               for r in regs[:8]],
    }
