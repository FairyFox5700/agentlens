"""Evaluation execution engine: claim, run bounded-concurrency batches, persist, aggregate, finalize.

Used identically by the in-process runner (execution_mode=inline), the Celery task (execution_mode=celery) and tests.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from agentlens.apps.base import AdapterContext
from agentlens.apps.registry import get_adapter
from agentlens.canonical import sha256_hex
from agentlens.config import Settings
from agentlens.domain import AppResult, TestCaseData
from agentlens.models import EvaluationResult, Experiment, ExperimentMetric, Trace
from agentlens.runner.aggregate import compute_metrics
from agentlens.runner.evaluation import evaluate_case
from agentlens.runner.trace_builder import build_case_trace
from agentlens.services import datasets as ds_svc
from agentlens.services import experiments as exp_svc
from agentlens.telemetry.traces import delete_traces, store_spans

log = logging.getLogger("agentlens.executor")
LEASE_SECONDS = 60


def _now() -> datetime:
    return datetime.now(UTC)


def claim(s: Session, experiment_id: str) -> bool:
    """Atomic claim: queued -> running, or take over a running experiment whose lease expired (crashed worker)."""
    now = _now()
    res = s.execute(
        update(Experiment)
        .where(Experiment.id == experiment_id,
               or_(Experiment.status == "queued",
                   and_(Experiment.status == "running", Experiment.lease_expires_at < now)))
        .values(status="running", attempts=Experiment.attempts + 1, lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
                started_at=func.coalesce(Experiment.started_at, now), error=None))
    s.commit()
    return bool(res.rowcount == 1)  # type: ignore[attr-defined]


def _invoke(adapter: Any, case: TestCaseData, seed: int, run_attempt: int, max_retries: int, timeout_ms: int,
            app_name: str, model: str) -> tuple[AppResult | None, str, str | None, int]:
    attempt = 0
    while True:
        try:
            res = adapter.invoke(case, AdapterContext(seed=seed, attempt=attempt, run_attempt=run_attempt,
                                                      application_name=app_name, model=model, timeout_ms=timeout_ms))
            if res.latency_ms > timeout_ms:
                return res, "timeout", f"exceeded timeout of {timeout_ms} ms (took {res.latency_ms} ms)", attempt
            return res, res.status, res.error, attempt
        except Exception as e:  # noqa: BLE001 - an item failure must never abort the run
            if attempt < max_retries:
                attempt += 1
                continue
            return None, "error", f"{type(e).__name__}: {e}", attempt


def _digest(rows: list[dict[str, Any]]) -> str:
    return sha256_hex([{"case_id": r["case_id"], "status": r["status"], "output": r["output"], "scores": r["scores"],
                        "passed": r["passed"], "latency_ms": r["latency_ms"], "retries": r["retries"],
                        "tool_calls": r["tool_calls"]} for r in sorted(rows, key=lambda x: x["ord"])])


def finalize_metrics(s: Session, e: Experiment, settings: Settings) -> list[dict[str, Any]]:
    rows = exp_svc.result_dicts(s, e.id)
    s.execute(delete(ExperimentMetric).where(ExperimentMetric.experiment_id == e.id))
    for m in compute_metrics(rows, e.app_config.get("model", ""), settings.pricing):
        s.add(ExperimentMetric(experiment_id=e.id, name=m["name"], value=m["value"], n=m["n"],
                               direction=m["direction"], kind=m["kind"]))
    s.flush()
    return rows


def execute_experiment(session_factory: sessionmaker[Session], settings: Settings, experiment_id: str,
                       after_batch: Callable[[int], None] | None = None) -> bool:
    """Returns True if this call executed (claimed) the experiment, False if it was a no-op."""
    with session_factory() as s:
        if not claim(s, experiment_id):
            return False
        e = s.get(Experiment, experiment_id)
        assert e is not None
        try:
            _run(s, e, settings, after_batch)
        except Exception as exc:  # noqa: BLE001
            log.exception("experiment %s crashed", experiment_id)
            s.rollback()
            e = s.get(Experiment, experiment_id)
            assert e is not None
            e.status, e.error, e.finished_at = "failed", f"{type(exc).__name__}: {exc}", _now()
            s.commit()
    return True


def _run(s: Session, e: Experiment, settings: Settings, after_batch: Callable[[int], None] | None) -> None:
    from agentlens.models import DatasetVersion

    version = s.get(DatasetVersion, e.dataset_version_id)
    assert version is not None
    cases = [TestCaseData(**c) for c in ds_svc.version_cases(s, version)]
    ords = {c.id: i for i, c in enumerate(cases)}
    done = set(s.scalars(select(EvaluationResult.case_id).where(EvaluationResult.experiment_id == e.id)).all())
    pending = [c for c in cases if c.id not in done]
    cfg = e.run_config
    adapter = get_adapter(e.app_config["adapter"], e.app_config.get("params", {}), settings=settings)
    app_name = e.app_config.get("application_name") or e.app_config["adapter"]
    model = e.app_config.get("model", "")
    cancelled = False
    bs, workers = int(cfg.get("batch_size", 10)), int(cfg.get("workers", 1))
    for i in range(0, len(pending), bs):
        batch = pending[i:i + bs]
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                outs = list(pool.map(lambda c: _invoke(adapter, c, e.seed, e.attempts, int(cfg.get("max_retries", 1)),
                                                       int(cfg.get("timeout_ms", 30000)), app_name, model), batch))
        else:
            outs = [_invoke(adapter, c, e.seed, e.attempts, int(cfg.get("max_retries", 1)),
                            int(cfg.get("timeout_ms", 30000)), app_name, model) for c in batch]
        for case, (res, status, error, retries) in zip(batch, outs, strict=True):
            scores: dict[str, Any] = {}
            passed = False
            if res is not None and status == "ok":
                scores, passed = evaluate_case(case, res, e.application_type, e.eval_config)
            started = _now()
            latency = res.latency_ms if res is not None else 0
            if status == "timeout":
                latency = int(cfg.get("timeout_ms", 30000))
            spans = build_case_trace(experiment_id=e.id, case_id=case.id, result=res, status=status, error=error,
                                     application_id=app_name, model=model, started=started,
                                     org_resource={}, retries=retries, latency_ms=latency)
            # Experiment traces describe the evaluated workflow, not only transport execution.
            # Preserve successful application spans, but make a failed evaluation gate
            # attributable in the synthetic trace instead of returning an error-free trace.
            if status == "ok" and not passed and not any(span.status == "error" for span in spans):
                spans[0].status = "error"
                spans[0].status_message = "evaluation gate failed"
                spans[0].attributes["error.type"] = "EvaluationFailure"
            store_spans(s, e.org_id, spans, capture_content=settings.capture_content,
                        extra_patterns=settings.redact_extra_patterns, origin="experiment", source=e.source,
                        experiment_id=e.id, case_id=case.id)
            s.add(EvaluationResult(
                experiment_id=e.id, case_id=case.id, ord=ords[case.id], status=status, error=error,
                output=(res.output if res and status == "ok" else {}),
                retrieved=[d.model_dump() for d in (res.retrieved if res else [])],
                tool_calls=[t.model_dump() for t in (res.tool_calls if res else [])],
                scores=scores, passed=passed, latency_ms=latency, input_tokens=res.input_tokens if res else 0,
                output_tokens=res.output_tokens if res else 0, model_calls=res.model_calls if res else 0,
                retries=retries, trace_id=spans[0].trace_id))
        s.flush()
        e.completed_cases = s.scalar(select(func.count()).select_from(EvaluationResult)
                                     .where(EvaluationResult.experiment_id == e.id)) or 0
        e.failed_cases = s.scalar(select(func.count()).select_from(EvaluationResult)
                                  .where(EvaluationResult.experiment_id == e.id, EvaluationResult.status != "ok")) or 0
        e.lease_expires_at = _now() + timedelta(seconds=LEASE_SECONDS)
        s.commit()
        if after_batch:
            after_batch(e.completed_cases)
        s.refresh(e)
        if e.cancel_requested:
            cancelled = True
            break
    rows = finalize_metrics(s, e, settings)
    e.completed_cases = len(rows)
    e.failed_cases = sum(1 for r in rows if r["status"] != "ok")
    e.finished_at = _now()
    e.lease_expires_at = None
    if cancelled:
        e.status = "cancelled"
    else:
        e.status = "completed"
        e.results_digest = _digest(rows)
    s.commit()
    if e.status == "completed" and e.baseline_experiment_id:
        from agentlens.services import regressions as reg_svc

        reg_svc.auto_report(s, e)
        s.commit()


def purge_experiment_failures(s: Session, e: Experiment) -> int:
    """Delete error/timeout results (and their traces) so a retry run re-executes only those cases."""
    bad = s.scalars(select(EvaluationResult).where(EvaluationResult.experiment_id == e.id,
                                                   EvaluationResult.status != "ok")).all()
    tids = [r.trace_id for r in bad if r.trace_id]
    if tids:
        traces = s.scalars(select(Trace).where(Trace.org_id == e.org_id, Trace.trace_id.in_(tids))).all()
        delete_traces(s, list(traces))
    for r in bad:
        s.delete(r)
    s.flush()
    return len(bad)
