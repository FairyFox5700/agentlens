"""Small deterministic BM25 (ties broken by document id)."""
from __future__ import annotations

import math
from collections import Counter

from agentlens.metrics.text import tokens

QUESTION_WORDS = frozenset("what which who whom whose when where why how is are was were do does did the a an of in on at to for "
                           "from by with and or can could would should may might".split())


def query_tokens(q: str) -> list[str]:
    return [t for t in tokens(q) if t not in QUESTION_WORDS]


def bm25_rank(query: str, docs: list[tuple[str, str]], k1: float = 1.5, b: float = 0.75) -> list[tuple[str, float]]:
    q = query_tokens(query)
    toks = {d: tokens(t) for d, t in docs}
    n = len(docs)
    avg = (sum(len(v) for v in toks.values()) / n) if n else 1.0
    df: Counter[str] = Counter()
    for v in toks.values():
        df.update(set(v))
    scores: list[tuple[str, float]] = []
    for d, _ in docs:
        tf = Counter(toks[d])
        s = 0.0
        for term in q:
            if tf[term] == 0:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            s += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * len(toks[d]) / avg))
        scores.append((d, round(s, 10)))
    return sorted(scores, key=lambda x: (-x[1], x[0]))
