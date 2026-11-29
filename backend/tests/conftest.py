"""Shared fixtures: a fresh SQLite database + app per test, two tenants with API keys."""
from __future__ import annotations

import os

os.environ.setdefault("AGENTLENS_EXECUTION_MODE", "inline")

import pytest
from fastapi.testclient import TestClient

from agentlens.config import Settings
from agentlens.main import create_app
from agentlens.security import create_organization_with_key


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(database_url=f"sqlite:///{tmp_path / 'agentlens.db'}", execution_mode="inline",
                    env="test", bootstrap_org=None, bootstrap_api_key=None)


@pytest.fixture()
def app(settings):
    return create_app(settings)


@pytest.fixture()
def client(app):
    with TestClient(app) as c:
        yield c


def _org(app, name):
    with app.state.session_factory() as s:
        org, key = create_organization_with_key(s, name)
        s.commit()
        return {"id": org.id, "key": key, "headers": {"X-API-Key": key}}


@pytest.fixture()
def org_a(app, client):
    return _org(app, "org-a")


@pytest.fixture()
def org_b(app, client):
    return _org(app, "org-b")


@pytest.fixture()
def hdr(org_a):
    return org_a["headers"]


def llm_cases(n: int = 3, prefix: str = "t"):
    return [
        {"id": f"{prefix}_{i:03d}", "input": {"question": f"What is {i}+{i}?"},
         "expected_output": {"answer": str(i + i)}, "tags": ["math"] if i % 2 else ["other"], "metadata": {}}
        for i in range(1, n + 1)
    ]
