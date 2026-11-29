"""Slice 2: consistent error envelope and pagination bounds."""


def test_validation_error_shape(client, hdr):
    r = client.post("/api/datasets", headers=hdr, json={"name": "", "application_type": "bogus", "cases": []})
    assert r.status_code == 422
    e = r.json()["error"]
    assert e["code"] == "validation_error" and isinstance(e["details"], list) and e["details"]


def test_not_found_shape(client, hdr):
    r = client.get("/api/datasets/00000000-0000-0000-0000-000000000000", headers=hdr)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.get("/api/datasets/not-a-uuid", headers=hdr)
    assert r.status_code == 404


def test_pagination_limits_validated(client, hdr):
    assert client.get("/api/datasets?limit=0", headers=hdr).status_code == 422
    assert client.get("/api/datasets?limit=1000", headers=hdr).status_code == 422
    r = client.get("/api/datasets?limit=5&offset=0", headers=hdr).json()
    assert set(r) >= {"items", "total", "limit", "offset"}


def test_readyz_checks_database(client):
    r = client.get("/readyz")
    assert r.status_code == 200 and r.json()["database"] == "ok"
