"""Experiment creation, serialization and dispatch."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentlens.apps.registry import ADAPTER_TYPES
from agentlens.canonical import sha256_hex
from agentlens.config import Settings
from agentlens.errors import ApiError, not_found
from agentlens.metrics.registry import default_registry
from agentlens.models import (
    Application,
    ApplicationVersion,
    EvaluationResult,
    EvaluatorDefinition,
    Experiment,
    ExperimentMetric,
    RegressionReport,
)
from agentlens.runner.evaluation import DEFAULTS
from agentlens.schemas import ExperimentCreate
from agentlens.services import datasets as ds_svc


def get_experiment(s: Session, org_id: str, experiment_id: str) -> Experiment:
    e = s.scalar(select(Experiment).where(Experiment.id == experiment_id, Experiment.org_id == org_id))
    if e is None:
        raise not_found("experiment")
    return e


def validate_adapter(settings: Settings, adapter: str, app_type: str) -> None:
    if adapter not in ADAPTER_TYPES:
        raise ApiError(422, "unknown_adapter", f"unknown adapter {adapter!r}; available: {sorted(ADAPTER_TYPES)}")
    if adapter == "agentflow" and not settings.agentflow_base_url:
        raise ApiError(422, "adapter_not_configured",
                       "adapter 'agentflow' requires AGENTLENS_AGENTFLOW_BASE_URL to be set")
    if ADAPTER_TYPES[adapter] != app_type:
        raise ApiError(422, "adapter_mismatch",
                       f"adapter {adapter!r} is for {ADAPTER_TYPES[adapter]!r} applications, dataset is {app_type!r}")


def resolve_eval_config(s: Session, org_id: str, body: ExperimentCreate, app_type: str) -> dict[str, Any]:
    base = DEFAULTS[app_type]
    metrics: list[str] | None = None
    gate: list[str] | None = None
    params: dict[str, Any] = {"k": 3}
    if body.evaluator_id:
        ev = s.scalar(select(EvaluatorDefinition).where(EvaluatorDefinition.id == body.evaluator_id,
                                                        EvaluatorDefinition.org_id == org_id))
        if ev is None:
            raise not_found("evaluator")
        if ev.application_type != app_type:
            raise ApiError(422, "evaluator_mismatch", "evaluator application type differs from dataset type")
        metrics, gate, params = list(ev.metrics), list(ev.gate), {**params, **ev.params}
    if body.evaluation:
        metrics = body.evaluation.metrics or metrics
        gate = body.evaluation.gate or gate
        params = {**params, **body.evaluation.params}
    metrics = metrics or list(base["metrics"])
    for m in metrics + list(gate or []):
        try:
            metric = default_registry.get(m)
        except KeyError:
            raise ApiError(422, "unknown_metric", f"unknown metric {m!r}") from None
        if app_type not in metric.supported_application_types:
            raise ApiError(422, "metric_not_applicable", f"metric {m!r} does not support {app_type!r} applications")
    if not gate:
        gate = [g for g in base["gate"] if g in metrics] or metrics[:1]
    return {"metrics": metrics, "gate": gate, "params": params}


def create_experiment(s: Session, settings: Settings, org_id: str, body: ExperimentCreate) -> Experiment:
    ds = ds_svc.get_dataset(s, org_id, body.dataset_id)
    version = ds_svc.get_version(s, ds, body.dataset_version) if body.dataset_version else ds_svc.latest_version(s, ds)
    spec: dict[str, Any]
    app_id: str | None = None
    app_version_id: str | None = None
    if body.application_version_id:
        av = s.get(ApplicationVersion, body.application_version_id)
        app = s.get(Application, av.application_id) if av else None
        if av is None or app is None or app.org_id != org_id:
            raise not_found("application version")
        if app.application_type != ds.application_type:
            raise ApiError(422, "adapter_mismatch", "application type differs from dataset type")
        app_id, app_version_id = app.id, av.id
        spec = {"adapter": av.adapter, "label": av.label, "model": av.model, "prompt_version": av.prompt_version,
                "params": dict(av.params), "application_name": app.name}
    elif body.application:
        a = body.application
        spec = {"adapter": a.adapter, "label": a.label or a.adapter, "model": a.model, "prompt_version": a.prompt_version,
                "params": dict(a.params), "application_name": a.adapter}
    else:
        raise ApiError(422, "validation_error", "provide 'application' or 'application_version_id'")
    validate_adapter(settings, spec["adapter"], ds.application_type)
    eval_config = resolve_eval_config(s, org_id, body, ds.application_type)
    if body.baseline_experiment_id:
        base = get_experiment(s, org_id, body.baseline_experiment_id)
        if base.dataset_id != ds.id or base.application_type != ds.application_type:
            raise ApiError(422, "baseline_mismatch", "baseline experiment must use the same dataset")
    run_config = body.run_config.model_dump()
    e = Experiment(
        org_id=org_id, name=body.name, dataset_id=ds.id, dataset_version_id=version.id, dataset_version=version.version,
        application_id=app_id, application_version_id=app_version_id, application_type=ds.application_type,
        app_config=spec, eval_config=eval_config, run_config=run_config,
        regression_policy=body.regression_policy or {}, seed=body.seed, source=body.source,
        baseline_experiment_id=body.baseline_experiment_id, total_cases=version.case_count, status="created",
        config_hash=sha256_hex({"dataset": version.content_hash, "app": spec, "eval": eval_config, "seed": body.seed,
                                "run": {k: v for k, v in run_config.items() if k not in ("workers", "batch_size")}}))
    s.add(e)
    s.flush()
    return e


def metric_rows(s: Session, experiment_id: str) -> list[dict[str, Any]]:
    rows = s.scalars(select(ExperimentMetric).where(ExperimentMetric.experiment_id == experiment_id)).all()
    kind_rank = {"summary": 0, "deterministic": 1, "reliability": 2, "cost": 3}
    out = [{"name": m.name, "value": m.value, "n": m.n, "direction": m.direction, "kind": m.kind} for m in rows]
    return sorted(out, key=lambda m: (kind_rank.get(m["kind"], 9), m["name"]))


def experiment_out(s: Session, e: Experiment, with_metrics: bool = True) -> dict[str, Any]:
    out = {
        "id": e.id, "name": e.name, "status": e.status, "dataset_id": e.dataset_id, "dataset_version": e.dataset_version,
        "application_id": e.application_id, "application_version_id": e.application_version_id,
        "application_type": e.application_type, "app_config": e.app_config, "eval_config": e.eval_config,
        "run_config": e.run_config, "regression_policy": e.regression_policy, "config_hash": e.config_hash,
        "seed": e.seed, "baseline_experiment_id": e.baseline_experiment_id, "cancel_requested": e.cancel_requested,
        "total_cases": e.total_cases, "completed_cases": e.completed_cases, "failed_cases": e.failed_cases,
        "attempts": e.attempts, "results_digest": e.results_digest, "error": e.error, "source": e.source,
        "partial": e.status == "cancelled" and e.completed_cases < e.total_cases,
        "created_at": e.created_at, "queued_at": e.queued_at, "started_at": e.started_at, "finished_at": e.finished_at,
    }
    rep = s.scalar(select(RegressionReport).where(RegressionReport.candidate_experiment_id == e.id)
                   .order_by(RegressionReport.created_at.desc()))
    out["regression_report_id"] = rep.id if rep else None
    out["regression_verdict"] = rep.verdict if rep else None
    if with_metrics:
        out["metrics"] = metric_rows(s, e.id)
    return out


def result_out(r: EvaluationResult) -> dict[str, Any]:
    return {"case_id": r.case_id, "ord": r.ord, "status": r.status, "error": r.error, "output": r.output,
            "retrieved": r.retrieved, "tool_calls": r.tool_calls, "scores": r.scores, "passed": r.passed,
            "latency_ms": r.latency_ms, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "model_calls": r.model_calls, "retries": r.retries, "trace_id": r.trace_id}


def result_dicts(s: Session, experiment_id: str) -> list[dict[str, Any]]:
    rows = s.scalars(select(EvaluationResult).where(EvaluationResult.experiment_id == experiment_id)
                     .order_by(EvaluationResult.ord)).all()
    return [result_out(r) for r in rows]
