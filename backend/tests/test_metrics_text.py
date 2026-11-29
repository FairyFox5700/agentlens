"""Slice 1 (RED first): deterministic text metrics with golden values."""
import pytest

from agentlens.domain import AppResult, TestCaseData
from agentlens.metrics.text import (
    ExactMatch,
    TokenF1,
    normalize_text,
    token_f1_score,
)


def case(expected: str, **kw) -> TestCaseData:
    return TestCaseData(id="c1", input={"question": "q"}, expected_output={"answer": expected}, **kw)


def res(answer: str) -> AppResult:
    return AppResult(output={"answer": answer})


@pytest.mark.parametrize(
    "raw,norm",
    [
        ("The Eiffel Tower.", "eiffel tower"),
        ("  A   cat, sat! ", "cat sat"),
        ("", ""),
        ("An Apple", "apple"),
    ],
)
def test_normalize_text_golden(raw, norm):
    assert normalize_text(raw) == norm


@pytest.mark.parametrize(
    "pred,truth,expected",
    [
        ("the cat sat", "the cat sat on the mat", 2 / 3),
        ("cat cat cat", "cat", 0.5),  # repeated tokens counted by multiplicity: p=1/3 r=1
        ("", "", 1.0),
        ("", "something", 0.0),
        ("something", "", 0.0),
        ("paris", "paris", 1.0),
        ("berlin", "paris", 0.0),
    ],
)
def test_token_f1_golden(pred, truth, expected):
    assert token_f1_score(pred, truth) == pytest.approx(expected)


def test_exact_match_normalizes():
    r = ExactMatch().evaluate(case("Eiffel Tower"), res("the Eiffel Tower."))
    assert r.score == 1.0 and r.passed is True
    r = ExactMatch().evaluate(case("Eiffel Tower"), res("Tokyo Tower"))
    assert r.score == 0.0 and r.passed is False


def test_token_f1_metric_threshold_and_schema():
    r = TokenF1().evaluate(case("the cat sat on the mat"), res("the cat sat"))
    assert r.score == pytest.approx(2 / 3)
    assert r.passed is True  # default threshold 0.5
    assert set(r.model_dump()) == {"metric_name", "score", "passed", "reasoning", "evidence", "metadata"}
    assert r.metric_name == "token_f1"


def test_metric_interface_attributes():
    m = TokenF1()
    assert m.metric_id == "token_f1"
    assert m.metric_name
    assert m.description
    assert "llm" in m.supported_application_types
    assert isinstance(m.input_schema, dict) and isinstance(m.output_schema, dict)
    assert m.direction == "higher"
