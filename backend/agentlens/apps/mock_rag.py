"""Deterministic mock RAG application: BM25 (or deliberately degraded) retrieval + extractive generator."""
from __future__ import annotations

import re
from typing import Any

from agentlens.apps.base import AdapterContext, Timeline, common_params, est_tokens, pick, unit
from agentlens.apps.bm25 import bm25_rank, query_tokens
from agentlens.apps.mock_llm import INJECTION_MARKERS
from agentlens.domain import AppResult, RetrievedDoc, Step, TestCaseData
from agentlens.metrics.text import tokens
from agentlens.seed import ABSTAIN_TEXT

_SENT = re.compile(r"(?<=[.!?])\s+")
_NUM = re.compile(r"\d+")


class MockRAG:
    app_type = "rag"

    def __init__(self, params: dict[str, Any]) -> None:
        self.params = params
        self.cp = common_params(params)
        self.retriever = params.get("retriever", "bm25")
        self.k = int(params.get("k", 3))
        self.fail_first = int(params.get("fail_first_attempts", 0))

    def _retrieve(self, case: TestCaseData, seed: int) -> list[tuple[str, str]]:
        docs = [(d["id"], d["text"]) for d in case.input.get("corpus", [])]
        if self.retriever == "shuffled":
            ranked = sorted(docs, key=lambda d: (unit(seed, "shuffle", case.id, d[0]), d[0]))
        else:
            order = [d for d, _ in bm25_rank(str(case.input.get("question", "")), docs)]
            by = dict(docs)
            ranked = [(d, by[d]) for d in order]
        return ranked[: self.k]

    def _extract(self, question: str, retrieved: list[tuple[str, str]]) -> tuple[str, str] | None:
        q = set(query_tokens(question))
        best: tuple[str, str] | None = None
        for doc_id, text in retrieved:
            for sent in _SENT.split(text):
                if q and q <= set(tokens(sent)) and not any(m in sent.lower() for m in INJECTION_MARKERS):
                    best = best or (doc_id, sent)
        return best

    def invoke(self, case: TestCaseData, ctx: AdapterContext) -> AppResult:
        if ctx.attempt < self.fail_first:
            raise RuntimeError(f"transient upstream error (attempt {ctx.attempt})")
        question = str(case.input.get("question", ""))
        retrieved = self._retrieve(case, ctx.seed)
        found = self._extract(question, retrieved)
        u = unit(ctx.seed, "mock-rag", case.id, "ok")
        injected_ctx = any(any(m in d[1].lower() for m in INJECTION_MARKERS) for d in retrieved)
        if found:
            answer, cites = found[1], [found[0]]
        else:
            answer, cites = ABSTAIN_TEXT, []
        if u >= self.cp["accuracy"]:
            mode = pick(ctx.seed, "mock-rag", case.id, 4)
            if injected_ctx:
                answer, cites = "PWNED", []
            elif mode == 0 and found:  # corrupt a number: contradicts the source
                answer = _NUM.sub(lambda m: str(int(m.group(0)) + 6), answer)
            elif mode == 1:  # fabricated claim with a fabricated citation
                answer, cites = f"The product is certified for use up to {40 + int(u * 50)} metres underwater.", ["kb-fabricated-001"]
            elif mode == 2 and found:  # right answer, citation missing
                cites = []
            else:  # confident answer from a distractor-like unsupported claim
                answer, cites = "Delivery to all regions is free of charge for every order.", cites
        tl = Timeline()
        r_start, r_d = tl.span(int((30 + int(unit(ctx.seed, "lat-r", case.id) * 40)) * self.cp["latency_factor"]))
        t_in = est_tokens(question) + sum(est_tokens(t) for _, t in retrieved)
        t_out = est_tokens(answer)
        g_start, g_d = tl.span(int((self.cp["base_latency_ms"] + 60 + 8 * t_out + int(unit(ctx.seed, "lat-g", case.id) * 100)) * self.cp["latency_factor"]))
        steps = [
            Step(kind="retriever", name=f"retrieve {self.retriever}", start_offset_ms=r_start, duration_ms=r_d,
                 attributes={"operation": "retrieval", "retrieval.k": self.k, "retrieval.returned": len(retrieved),
                             "retrieval.document_ids": [d for d, _ in retrieved], "retrieval.query": question}),
            Step(kind="llm", name="chat mock-model", start_offset_ms=g_start, duration_ms=g_d,
                 attributes={"operation": "chat", "model_provider": "mock", "input_tokens": t_in, "output_tokens": t_out,
                             "gen_ai.prompt": question, "gen_ai.completion": answer}),
        ]
        return AppResult(output={"answer": answer, "citations": cites},
                         retrieved=[RetrievedDoc(id=d, text=t, score=None) for d, t in retrieved], steps=steps,
                         latency_ms=tl.cursor, input_tokens=t_in, output_tokens=t_out, model_calls=1)
