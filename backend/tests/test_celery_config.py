"""Celery/Redis production wiring (verified without a live Redis; see docs for the live-Redis gap)."""
from __future__ import annotations

from agentlens.config import Settings
from agentlens.worker.celery_app import create_celery
from tests.helpers import create_experiment, make_dataset


def test_celery_app_configuration():
    s = Settings(database_url="sqlite:///x.db", redis_url="redis://redis:6379/1", env="test")
    c = create_celery(s)
    assert c.conf.broker_url == "redis://redis:6379/1" and c.conf.result_backend == "redis://redis:6379/1"
    assert c.conf.task_acks_late is True and c.conf.task_reject_on_worker_lost is True
    assert c.conf.worker_prefetch_multiplier == 1
    assert c.conf.task_default_queue == "agentlens-experiments"
    assert "agentlens.run_experiment" in c.tasks
    t = c.tasks["agentlens.run_experiment"]
    assert t.max_retries >= 1 and t.acks_late is True


def test_celery_mode_enqueues_and_worker_task_executes(tmp_path, monkeypatch):
    """With task_always_eager the exact production code path (enqueue -> task -> executor) runs in-process."""
    from fastapi.testclient import TestClient

    from agentlens.main import create_app
    from agentlens.security import create_organization_with_key

    st = Settings(database_url=f"sqlite:///{tmp_path / 'c.db'}", execution_mode="celery", celery_eager=True,
                  env="test", bootstrap_org=None)
    app = create_app(st)
    with TestClient(app) as client:
        with app.state.session_factory() as s:
            _, key = create_organization_with_key(s, "o")
            s.commit()
        hdr = {"X-API-Key": key}
        ds = make_dataset(client, hdr, "llm")
        e = create_experiment(client, hdr, ds, "mock-llm")
        r = client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
        assert r.status_code == 202
        done = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
        assert done["status"] == "completed" and done["completed_cases"] == 40


def test_celery_mode_broker_down_is_503_and_experiment_stays_created(tmp_path):
    from fastapi.testclient import TestClient

    from agentlens.main import create_app
    from agentlens.security import create_organization_with_key

    st = Settings(database_url=f"sqlite:///{tmp_path / 'c.db'}", execution_mode="celery",
                  redis_url="redis://127.0.0.1:1/0", env="test", bootstrap_org=None)
    app = create_app(st)
    with TestClient(app) as client:
        with app.state.session_factory() as s:
            _, key = create_organization_with_key(s, "o")
            s.commit()
        hdr = {"X-API-Key": key}
        ds = make_dataset(client, hdr, "llm")
        e = create_experiment(client, hdr, ds, "mock-llm")
        r = client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
        assert r.status_code == 503 and r.json()["error"]["code"] == "queue_unavailable"
        assert client.get(f"/api/experiments/{e['id']}", headers=hdr).json()["status"] == "created"
