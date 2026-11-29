"""RAG answer metrics: groundedness, hallucination (claim/evidence), citations, context precision/recall."""
from __future__ import annotations

import re
from typing import Any

from agentlens.domain import AppResult, TestCaseData
from agentlens.metrics.base import EvalContext, Metric, MetricResult, answer_of
from agentlens.metrics.ranking import recall_at_k
from agentlens.metrics.text import tokens

STOP = frozenset(
    "is are was were be been am do does did has have had of in on at to for from by with and or but if then so "
    "it its this that these those as into over than there their they he she we you i your our not no never".split()
)
_NEG = frozenset({"not", "no", "never", "cannot", "without"})
_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_SENT = re.compile(r"(?<=[.!?])\s+")


def content_tokens(s: str) -> list[str]:
    return [t for t in tokens(s) if t not in STOP]


def numbers_in(s: str) -> set[str]:
    return {m.replace(",", "") for m in _NUM.findall(s)}


_ABSTAIN = re.compile(r"\b(not enough information|insufficient information|cannot answer|can't answer|do not know|don't know|no information)\b", re.I)


def is_abstention(claim: str) -> bool:
    return bool(_ABSTAIN.search(claim))


def split_claims(answer: str) -> list[str]:
    """Sentence-level claims; explicit abstentions ('not enough information') are not factual claims."""
    return [c.strip() for c in _SENT.split(answer.strip()) if c.strip() and not is_abstention(c)]


def _snippet(text: str, n: int = 160) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def check_claim(claim: str, docs: list[Any]) -> dict[str, Any]:
    """Compare one claim with every retrieved document. Deterministic evidence matching."""
    ctoks = set(content_tokens(claim))
    cnums = numbers_in(claim)
    words = {t for t in ctoks if not _NUM.fullmatch(t)}
    cneg = bool(set(tokens(claim)) & _NEG)
    supporting: list[dict[str, Any]] = []
    contradicting: list[dict[str, Any]] = []
    best = 0.0
    for d in docs:
        dtoks = set(content_tokens(d.text))
        if not ctoks:
            continue
        overlap = len(ctoks & dtoks) / len(ctoks)
        word_overlap = len(words & dtoks) / len(words) if words else 0.0
        dnums = numbers_in(d.text)
        best = max(best, overlap)
        num_conflict = bool(cnums) and bool(dnums) and not (cnums <= dnums) and word_overlap >= 0.5
        neg_conflict = word_overlap >= 0.6 and (cneg != bool(set(tokens(d.text)) & _NEG))
        if num_conflict:
            contradicting.append({"doc_id": d.id, "snippet": _snippet(d.text),
                                  "reason": f"claim numbers {sorted(cnums)} not in document numbers {sorted(dnums)}"})
        elif neg_conflict:
            contradicting.append({"doc_id": d.id, "snippet": _snippet(d.text), "reason": "negation mismatch"})
        elif overlap >= 0.7 and (not cnums or cnums <= dnums):
            supporting.append({"doc_id": d.id, "snippet": _snippet(d.text), "overlap": round(overlap, 3)})
    if supporting:
        status, conf = "supported", round(min(1.0, max(s["overlap"] for s in supporting)), 3)
        expl = "claim tokens and numbers are covered by retrieved evidence"
    elif contradicting:
        status, conf = "contradicted", 0.8
        expl = contradicting[0]["reason"]
    else:
        status, conf = "unsupported", round(max(0.5, 1.0 - best), 3)
        expl = f"no retrieved document covers the claim (best token overlap {best:.2f})"
    return {"claim": claim, "support_status": status, "supporting_evidence": supporting,
            "contradicting_evidence": contradicting, "confidence": conf, "explanation": expl}


def citations_of(result: AppResult) -> list[str]:
    c = result.output.get("citations") or []
    return [str(x) for x in c] if isinstance(c, list) else []


class Hallucination(Metric):
    metric_id = "hallucination"
    evaluator_name = "Hallucination (claim vs. evidence)"
    description = ("Per-case 1.0 if any answer sentence is unsupported/contradicted by retrieved documents or any "
                   "citation points at a document that was not retrieved. Mean over cases = hallucination rate. "
                   "Deterministic lexical/numeric evidence matching, not an LLM judge.")
    supported_application_types = ("rag",)
    direction = "lower"
    threshold = 0.0

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        answer = answer_of(result.output)
        claims = split_claims(answer)
        evidence = [check_claim(c, result.retrieved) for c in claims]
        retrieved_ids = {d.id for d in result.retrieved}
        for cid in citations_of(result):
            if cid not in retrieved_ids:
                evidence.append({"claim": None, "citation": cid, "support_status": "fabricated_citation",
                                 "supporting_evidence": [], "contradicting_evidence": [], "confidence": 1.0,
                                 "explanation": f"cited document {cid!r} was not retrieved"})
        bad = [e for e in evidence if e["support_status"] != "supported"]
        score = 1.0 if bad else 0.0
        return self.make(score, ctx, evidence=evidence,
                         reasoning=f"{len(bad)} of {len(evidence)} checks failed" if bad else "all claims supported",
                         metadata={"claims": len(claims), "bad": len(bad)})


class Groundedness(Metric):
    metric_id = "groundedness"
    evaluator_name = "Groundedness"
    description = "Fraction of answer content tokens that occur in the retrieved context."
    supported_application_types = ("rag",)
    threshold = 0.8

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        toks = content_tokens(answer_of(result.output))
        if not toks:
            return self.make(0.0, ctx, reasoning="empty answer")
        ctxt = {t for d in result.retrieved for t in content_tokens(d.text)}
        hit = sum(1 for t in toks if t in ctxt)
        return self.make(hit / len(toks), ctx, reasoning=f"{hit}/{len(toks)} answer tokens grounded",
                         evidence=[{"ungrounded_tokens": sorted({t for t in toks if t not in ctxt})}])


class CitationAccuracy(Metric):
    metric_id = "citation_accuracy"
    evaluator_name = "Citation accuracy"
    description = "F1 between cited document ids and expected documents. Missing citations score 0."
    supported_application_types = ("rag",)
    threshold = 1.0

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp = set(case.expected_documents)
        if not exp:
            return self.not_applicable("case has no expected_documents")
        cited = set(citations_of(result))
        hit = len(exp & cited)
        if not cited or not hit:
            return self.make(0.0, ctx, reasoning="missing citation" if not cited else "wrong citation",
                             evidence=[{"cited": sorted(cited), "expected": sorted(exp)}])
        p, r = hit / len(cited), hit / len(exp)
        f1 = 2 * p * r / (p + r)
        return self.make(f1, ctx, reasoning=f"citation F1 {f1:.3f}",
                         evidence=[{"cited": sorted(cited), "expected": sorted(exp)}])


class ContextPrecision(Metric):
    metric_id = "context_precision"
    evaluator_name = "Context precision"
    description = "Average precision over retrieved context: mean of precision@rank at each relevant document."
    supported_application_types = ("rag",)
    threshold = 0.5

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        if not case.expected_documents:
            return self.not_applicable("case has no expected_documents")
        rel = set(case.expected_documents)
        hits, total = 0, 0.0
        for i, d in enumerate(result.retrieved, start=1):
            if d.id in rel:
                hits += 1
                total += hits / i
        return self.make(total / hits if hits else 0.0, ctx)


class ContextRecall(Metric):
    metric_id = "context_recall"
    evaluator_name = "Context recall"
    description = "Fraction of expected documents present anywhere in the retrieved context."
    supported_application_types = ("rag",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        if not case.expected_documents:
            return self.not_applicable("case has no expected_documents")
        ids = [d.id for d in result.retrieved]
        return self.make(recall_at_k(ids, case.expected_documents, max(len(ids), 1)), ctx)
