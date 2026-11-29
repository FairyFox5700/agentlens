"""Slice 1: groundedness, hallucination claim checks, citations."""
from agentlens.domain import AppResult, RetrievedDoc, TestCaseData
from agentlens.metrics.rag import (
    CitationAccuracy,
    ContextPrecision,
    ContextRecall,
    Groundedness,
    Hallucination,
)

CTX = [
    RetrievedDoc(id="d1", text="The Eiffel Tower is 330 metres tall and located in Paris."),
    RetrievedDoc(id="d2", text="The Louvre opened to the public in 1793."),
]


def mk(answer, citations=None, retrieved=CTX, expected_docs=None):
    case = TestCaseData(id="c", input={"question": "q"}, expected_output={"answer": "x"},
                        expected_documents=expected_docs if expected_docs is not None else ["d1"])
    res = AppResult(output={"answer": answer, "citations": citations or []}, retrieved=list(retrieved))
    return case, res


def test_supported_claim_not_hallucination():
    r = Hallucination().evaluate(*mk("The Eiffel Tower is 330 metres tall.", ["d1"]))
    assert r.score == 0.0 and r.passed is True
    assert r.evidence[0]["support_status"] == "supported"
    assert r.evidence[0]["supporting_evidence"][0]["doc_id"] == "d1"


def test_contradicted_numeric_claim():
    r = Hallucination().evaluate(*mk("The Eiffel Tower is 450 metres tall.", ["d1"]))
    assert r.score == 1.0 and r.passed is False
    ev = r.evidence[0]
    assert ev["support_status"] == "contradicted"
    assert ev["contradicting_evidence"][0]["doc_id"] == "d1"
    assert 0.0 <= ev["confidence"] <= 1.0 and ev["explanation"]


def test_unsupported_claim():
    r = Hallucination().evaluate(*mk("Bananas are purple fruits from Mars.", []))
    assert r.score == 1.0
    assert r.evidence[0]["support_status"] == "unsupported"


def test_fabricated_citation_is_hallucination():
    r = Hallucination().evaluate(*mk("The Eiffel Tower is 330 metres tall.", ["d9"]))
    assert r.score == 1.0
    assert any(e.get("support_status") == "fabricated_citation" for e in r.evidence)


def test_groundedness_fraction():
    case, res = mk("The Eiffel Tower is in Paris. Bananas are purple.", [])
    r = Groundedness().evaluate(case, res)
    assert 0.3 < r.score < 0.9


def test_groundedness_full():
    case, res = mk("Eiffel Tower is 330 metres tall", [])
    assert Groundedness().evaluate(case, res).score == 1.0


def test_citation_accuracy():
    case, res = mk("a", ["d1"], expected_docs=["d1"])
    assert CitationAccuracy().evaluate(case, res).score == 1.0
    case, res = mk("a", [], expected_docs=["d1"])
    assert CitationAccuracy().evaluate(case, res).score == 0.0  # missing citation
    case, res = mk("a", ["d2"], expected_docs=["d1"])
    assert CitationAccuracy().evaluate(case, res).score == 0.0  # wrong citation
    case, res = mk("a", [], expected_docs=[])
    assert CitationAccuracy().evaluate(case, res).score is None


def test_context_precision_and_recall():
    case, res = mk("a", [], retrieved=[RetrievedDoc(id="x", text=""), RetrievedDoc(id="d1", text="")], expected_docs=["d1"])
    # AP: relevant at rank 2 -> precision@2 = 0.5
    assert ContextPrecision().evaluate(case, res).score == 0.5
    assert ContextRecall().evaluate(case, res).score == 1.0
