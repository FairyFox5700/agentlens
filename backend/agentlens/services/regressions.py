"""Comparison service: loads persisted results and runs the pure regression engine."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agentlens.errors import ApiError, conflict
from agentlens.models import Experiment, RegressionReport
from agentlens.regression.engine import build_report
from agentlens.services import experiments as exp_svc


def preconditions(cand: Experiment, base: Experiment) -> None:
    for name, e in (("candidate", cand), ("baseline", base)):
        if e.status != "completed":
            raise conflict(f"{name} experiment is {e.status}, must be completed", "experiment_not_completed")
    if cand.application_type != base.application_type:
        raise conflict("experiments have different application types", "type_mismatch")
    if cand.dataset_id != base.dataset_id or cand.dataset_version != base.dataset_version:
        raise conflict("experiments must use the same dataset and dataset version", "dataset_mismatch")


def compare(s: Session, org_id: str, cand: Experiment, baseline_id: str | None) -> dict[str, Any]:
    bid = baseline_id or cand.baseline_experiment_id
    if not bid:
        raise ApiError(400, "no_baseline", "no baseline: pass ?baseline_id= or set baseline_experiment_id on the experiment")
    base = exp_svc.get_experiment(s, org_id, bid)
    preconditions(cand, base)
    return build_report(
        candidate=_cfg(cand), baseline=_cfg(base),
        cand_metrics=exp_svc.metric_rows(s, cand.id), base_metrics=exp_svc.metric_rows(s, base.id),
        cand_results=exp_svc.result_dicts(s, cand.id), base_results=exp_svc.result_dicts(s, base.id),
        policy=cand.regression_policy)


def _cfg(e: Experiment) -> dict[str, Any]:
    return {"id": e.id, "dataset_id": e.dataset_id, "dataset_version": e.dataset_version, "app_config": e.app_config,
            "eval_config": e.eval_config, "seed": e.seed, "application_type": e.application_type}


def auto_report(s: Session, cand: Experiment) -> RegressionReport | None:
    assert cand.baseline_experiment_id
    base = s.get(Experiment, cand.baseline_experiment_id)
    s.execute(delete(RegressionReport).where(RegressionReport.candidate_experiment_id == cand.id,
                                             RegressionReport.baseline_experiment_id == cand.baseline_experiment_id))
    if base is None or base.status != "completed":
        return None
    try:
        report = compare(s, cand.org_id, cand, None)
    except ApiError:
        return None
    row = RegressionReport(org_id=cand.org_id, candidate_experiment_id=cand.id, baseline_experiment_id=base.id,
                           verdict=report["verdict"], severity=report["severity"], report=report, source=cand.source)
    s.add(row)
    s.flush()
    return row


def report_out(r: RegressionReport, full: bool = False) -> dict[str, Any]:
    out = {"id": r.id, "candidate_experiment_id": r.candidate_experiment_id,
           "baseline_experiment_id": r.baseline_experiment_id, "verdict": r.verdict, "severity": r.severity,
           "source": r.source, "created_at": r.created_at,
           "summary": {"flips": r.report.get("flips"), "reason": r.report.get("verdict_reason"),
                       "regressed_metrics": [m["metric"] for m in r.report.get("metrics", []) if m["status"] == "regressed"]}}
    if full:
        out["report"] = r.report
    return out


def list_reports(s: Session, org_id: str, verdict: str | None, limit: int, offset: int) -> tuple[list[RegressionReport], int]:
    from sqlalchemy import func
    q = select(RegressionReport).where(RegressionReport.org_id == org_id)
    if verdict:
        q = q.where(RegressionReport.verdict == verdict)
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = s.scalars(q.order_by(RegressionReport.created_at.desc(), RegressionReport.id).limit(limit).offset(offset)).all()
    return list(rows), total
