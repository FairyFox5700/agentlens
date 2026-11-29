"""Celery application (production execution path). Broker/back-end: Redis."""
from __future__ import annotations

from celery import Celery

from agentlens.config import Settings

QUEUE = "agentlens-experiments"
TASK_NAME = "agentlens.run_experiment"


def create_celery(settings: Settings | None = None) -> Celery:
    settings = settings or Settings()
    app = Celery("agentlens", broker=settings.broker, backend=settings.result_backend)
    app.conf.update(
        task_acks_late=True,                 # message is re-delivered if the worker dies mid-experiment
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,        # long-running tasks: one at a time per process
        task_default_queue=QUEUE,
        task_track_started=True,
        task_always_eager=settings.celery_eager,
        task_eager_propagates=False,
        broker_connection_retry_on_startup=True,
        broker_transport_options={"visibility_timeout": 3600, "socket_connect_timeout": 2, "max_retries": 1},
        broker_connection_max_retries=1,
        result_expires=3600,
        task_serializer="json", accept_content=["json"], result_serializer="json",
    )

    @app.task(name=TASK_NAME, bind=True, shared=False, acks_late=True, ignore_result=True, max_retries=3, default_retry_delay=5)
    def run_experiment(self, experiment_id: str) -> bool:  # type: ignore[no-untyped-def]
        # Late imports keep `celery -A agentlens.worker.celery_app` start-up light and avoid import cycles.
        from agentlens.db import init_db, make_engine, make_session_factory
        from agentlens.runner.executor import execute_experiment

        engine = make_engine(settings.database_url)
        init_db(engine)
        try:
            return execute_experiment(make_session_factory(engine), settings, experiment_id)
        except Exception as exc:  # noqa: BLE001 - infrastructure failure (e.g. DB down): let Celery retry
            raise self.retry(exc=exc) from exc

    return app


celery_app = create_celery()
