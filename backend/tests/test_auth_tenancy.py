"""Slice 2: API-key auth and tenant isolation."""
from tests.conftest import llm_cases


def test_health_is_open(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_missing_and_invalid_key_rejected_with_consistent_error(client):
    for h in ({}, {"X-API-Key": "nope"}):
        r = client.get("/api/datasets", headers=h)
        assert r.status_code == 401
        body = r.json()
        assert set(body["error"]) >= {"code", "message"} and body["error"]["code"] == "unauthorized"


def test_bearer_token_accepted(client, org_a):
    r = client.get("/api/datasets", headers={"Authorization": f"Bearer {org_a['key']}"})
    assert r.status_code == 200


def test_every_api_route_requires_auth(app, client):
    skipped = {"/healthz", "/readyz", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    for route in app.routes:
        path = getattr(route, "path", "")
        if path in skipped or not (path.startswith("/api") or path.startswith("/v1")):
            continue
        for method in getattr(route, "methods", set()) - {"HEAD", "OPTIONS"}:
            concrete = path.replace("{", "").replace("}", "")
            r = client.request(method, concrete, json={})
            assert r.status_code == 401, (method, path, r.status_code)


def test_tenant_isolation_datasets(client, org_a, org_b):
    r = client.post("/api/datasets", headers=org_a["headers"],
                    json={"name": "private", "application_type": "llm", "cases": llm_cases(2)})
    assert r.status_code == 201
    did = r.json()["id"]
    assert client.get(f"/api/datasets/{did}", headers=org_b["headers"]).status_code == 404
    assert client.get("/api/datasets", headers=org_b["headers"]).json()["total"] == 0
    assert client.get("/api/datasets", headers=org_a["headers"]).json()["total"] == 1
    assert client.post(f"/api/datasets/{did}/versions", headers=org_b["headers"],
                       json={"cases": llm_cases(1)}).status_code == 404
    # same name allowed in another tenant
    r2 = client.post("/api/datasets", headers=org_b["headers"],
                     json={"name": "private", "application_type": "llm", "cases": llm_cases(1)})
    assert r2.status_code == 201


def test_revoked_key_rejected(app, client, org_a):
    from agentlens.models import ApiKey
    with app.state.session_factory() as s:
        for k in s.query(ApiKey).all():
            k.revoked = True
        s.commit()
    assert client.get("/api/datasets", headers=org_a["headers"]).status_code == 401
