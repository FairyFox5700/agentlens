"""Slice 2: immutable versioned datasets."""
import json

import pytest

from tests.conftest import llm_cases


def mk(client, hdr, name="d1", cases=None, app_type="llm", **extra):
    r = client.post("/api/datasets", headers=hdr, json={"name": name, "description": "desc",
                    "application_type": app_type, "cases": cases or llm_cases(4), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_dataset_has_v1_and_hash(client, hdr):
    d = mk(client, hdr)
    assert d["latest_version"] == 1 and d["case_count"] == 4 and d["application_type"] == "llm"
    assert d["source"] == "live"
    vs = client.get(f"/api/datasets/{d['id']}/versions", headers=hdr).json()["items"]
    assert len(vs[0]["content_hash"]) == 64


def test_seeded_label_is_explicit(client, hdr):
    d = mk(client, hdr, name="seeded", source="seeded_demo")
    assert d["source"] == "seeded_demo"


def test_duplicate_name_conflict(client, hdr):
    mk(client, hdr)
    r = client.post("/api/datasets", headers=hdr, json={"name": "d1", "application_type": "llm", "cases": llm_cases(1)})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"


@pytest.mark.parametrize("bad", [
    [],  # empty
    [{"input": {}, "expected_output": {}}],  # missing id
    [{"id": "a", "input": {}}, {"id": "a", "input": {}}],  # duplicate ids
    [{"id": "a", "input": "notdict"}],  # wrong type
])
def test_invalid_cases_rejected_422(client, hdr, bad):
    r = client.post("/api/datasets", headers=hdr, json={"name": "bad", "application_type": "llm", "cases": bad})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert client.get("/api/datasets", headers=hdr).json()["total"] == 0  # nothing stored


def test_new_version_keeps_old_version_intact(client, hdr):
    d = mk(client, hdr)
    new_cases = llm_cases(4)
    new_cases[0]["expected_output"] = {"answer": "CHANGED"}
    r = client.post(f"/api/datasets/{d['id']}/versions", headers=hdr, json={"cases": new_cases, "note": "fix t1"})
    assert r.status_code == 201
    v2 = r.json()
    assert v2["version"] == 2 and v2["parent_version"] == 1 and v2["note"] == "fix t1"
    old = client.get(f"/api/datasets/{d['id']}/versions/1/cases", headers=hdr).json()["items"]
    new = client.get(f"/api/datasets/{d['id']}/versions/2/cases", headers=hdr).json()["items"]
    assert old[0]["expected_output"] == {"answer": "2"}
    assert new[0]["expected_output"] == {"answer": "CHANGED"}


def test_edit_cases_via_edits(client, hdr):
    d = mk(client, hdr)
    r = client.post(f"/api/datasets/{d['id']}/versions", headers=hdr, json={
        "edits": {"upsert": [{"id": "t_001", "input": {"question": "q"}, "expected_output": {"answer": "x"}},
                             {"id": "t_new", "input": {"question": "n"}, "expected_output": {"answer": "y"}}],
                  "remove": ["t_002"]}})
    assert r.status_code == 201
    assert r.json()["case_count"] == 4  # 4 - 1 removed + 1 new
    ids = [c["id"] for c in client.get(f"/api/datasets/{d['id']}/versions/2/cases", headers=hdr).json()["items"]]
    assert "t_002" not in ids and "t_new" in ids
    assert client.get(f"/api/datasets/{d['id']}/versions/1/cases", headers=hdr).json()["total"] == 4


def test_identical_content_is_deduplicated(client, hdr):
    d = mk(client, hdr)
    r = client.post(f"/api/datasets/{d['id']}/versions", headers=hdr, json={"cases": llm_cases(4)})
    assert r.status_code == 200 and r.json()["deduplicated"] is True and r.json()["version"] == 1
    assert len(client.get(f"/api/datasets/{d['id']}/versions", headers=hdr).json()["items"]) == 1


def test_key_order_does_not_change_hash(client, hdr):
    d = mk(client, hdr, cases=[{"id": "a", "input": {"x": 1, "y": 2}, "expected_output": {"answer": "z"}}])
    r = client.post(f"/api/datasets/{d['id']}/versions", headers=hdr,
                    json={"cases": [{"expected_output": {"answer": "z"}, "input": {"y": 2, "x": 1}, "id": "a"}]})
    assert r.json()["deduplicated"] is True


def test_import_jsonl_and_json_and_export_roundtrip(client, hdr):
    d = mk(client, hdr)
    lines = "\n".join(json.dumps(c) for c in llm_cases(6, prefix="j"))
    r = client.post(f"/api/datasets/{d['id']}/import", headers=hdr, json={"format": "jsonl", "content": lines})
    assert r.status_code == 201 and r.json()["case_count"] == 6 and r.json()["version"] == 2
    exp = client.get(f"/api/datasets/{d['id']}/versions/2/export?format=jsonl", headers=hdr)
    assert exp.status_code == 200
    back = [json.loads(x) for x in exp.text.strip().splitlines()]
    assert [c["id"] for c in back] == [f"j_{i:03d}" for i in range(1, 7)]
    exp_json = client.get(f"/api/datasets/{d['id']}/versions/2/export?format=json", headers=hdr).json()
    assert len(exp_json["cases"]) == 6 and exp_json["dataset"]["version"] == 2
    r = client.post(f"/api/datasets/{d['id']}/import", headers=hdr,
                    json={"format": "json", "content": json.dumps(llm_cases(2, prefix="k"))})
    assert r.json()["case_count"] == 2


def test_import_reports_line_numbers_and_stores_nothing(client, hdr):
    d = mk(client, hdr)
    content = json.dumps(llm_cases(1)[0]) + "\n{not json}\n" + json.dumps({"input": {}})
    r = client.post(f"/api/datasets/{d['id']}/import", headers=hdr, json={"format": "jsonl", "content": content})
    assert r.status_code == 422
    lines = {e["line"] for e in r.json()["error"]["details"]}
    assert lines == {2, 3}
    assert len(client.get(f"/api/datasets/{d['id']}/versions", headers=hdr).json()["items"]) == 1


def test_filter_by_tag_and_pagination(client, hdr):
    d = mk(client, hdr, cases=llm_cases(10))
    r = client.get(f"/api/datasets/{d['id']}/versions/1/cases?tag=math", headers=hdr).json()
    assert r["total"] == 5 and all("math" in c["tags"] for c in r["items"])
    p1 = client.get(f"/api/datasets/{d['id']}/versions/1/cases?limit=4&offset=0", headers=hdr).json()
    p2 = client.get(f"/api/datasets/{d['id']}/versions/1/cases?limit=4&offset=4", headers=hdr).json()
    ids = [c["id"] for c in p1["items"] + p2["items"]]
    assert len(set(ids)) == 8 and p1["total"] == 10


def test_duplicate_dataset(client, hdr):
    d = mk(client, hdr)
    r = client.post(f"/api/datasets/{d['id']}/duplicate", headers=hdr, json={"name": "copy"})
    assert r.status_code == 201
    c = r.json()
    assert c["id"] != d["id"] and c["case_count"] == 4 and c["latest_version"] == 1
    a = client.get(f"/api/datasets/{d['id']}/versions", headers=hdr).json()["items"][0]["content_hash"]
    b = client.get(f"/api/datasets/{c['id']}/versions", headers=hdr).json()["items"][0]["content_hash"]
    assert a == b


def test_list_filter_and_history(client, hdr):
    mk(client, hdr, name="a", app_type="llm")
    mk(client, hdr, name="b", app_type="rag", cases=[{"id": "r1", "input": {"question": "q"}, "expected_output": {"answer": "a"},
                                                      "expected_documents": ["d1"]}])
    assert client.get("/api/datasets?application_type=rag", headers=hdr).json()["total"] == 1
    assert client.get("/api/datasets?limit=1", headers=hdr).json()["items"].__len__() == 1


def test_no_mutation_routes_on_versions(client, hdr):
    d = mk(client, hdr)
    for method in ("PUT", "PATCH", "DELETE"):
        r = client.request(method, f"/api/datasets/{d['id']}/versions/1", headers=hdr, json={})
        assert r.status_code in (404, 405)
        r = client.request(method, f"/api/datasets/{d['id']}/versions/1/cases", headers=hdr, json={})
        assert r.status_code == 405
