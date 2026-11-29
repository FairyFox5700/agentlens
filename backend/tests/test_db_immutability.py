"""Slice 2: immutability is enforced in the database, not only in the API."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.conftest import llm_cases


def seed(client, hdr):
    r = client.post("/api/datasets", headers=hdr, json={"name": "imm", "application_type": "llm", "cases": llm_cases(2)})
    assert r.status_code == 201
    return r.json()


@pytest.mark.parametrize("sql", [
    "UPDATE test_cases SET case_id = 'zzz'",
    "DELETE FROM test_cases",
    "UPDATE dataset_versions SET note = 'tampered'",
    "DELETE FROM dataset_versions",
])
def test_raw_sql_mutation_blocked(app, client, hdr, sql):
    seed(client, hdr)
    with app.state.session_factory() as s:
        with pytest.raises((DBAPIError, IntegrityError)):
            s.execute(text(sql))
            s.commit()


def test_orm_mutation_blocked(app, client, hdr):
    from agentlens.models import TestCase
    seed(client, hdr)
    with app.state.session_factory() as s:
        tc = s.query(TestCase).first()
        tc.case_id = "changed"
        with pytest.raises(Exception):
            s.commit()
