"""Start an experiment run according to the configured execution mode."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import BackgroundTasks, Request
from sqlalchemy.orm import Session

from agentlens.config import Settings
from agentlens.errors import ApiError
from agentlens.models import Experiment
from agentlens.runner.executor import execute_experiment


def enqueue(request: Request, s: Session, e: Experiment, bg: BackgroundTasks) -> None:
    settings: Settings = request.app.state.settings
    mode = settings.execution_mode
    if mode == "celery":
        from agentlens.worker.celery_app import TASK_NAME, create_celery

        celery = create_celery(settings)
        task = celery.tasks[TASK_NAME]
        try:
            if settings.celery_eager:
                e.status, e.queued_at = "queued", datetime.now(UTC)
                s.commit()
                task.apply_async(args=[e.id])  # eager: executes in-process through the exact production task body
                return
            task.apply_async(args=[e.id], retry=False)
        except Exception as exc:  # noqa: BLE001 - broker unreachable
            s.rollback()
            raise ApiError(503, "queue_unavailable", f"cannot reach the task queue: {type(exc).__name__}") from exc
        e.status, e.queued_at = "queued", datetime.now(UTC)
        s.commit()
        return
    e.status, e.queued_at = "queued", datetime.now(UTC)
    s.commit()
    if mode == "inline":
        bg.add_task(execute_experiment, request.app.state.session_factory, settings, e.id)
