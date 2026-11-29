"""Application-under-test port."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Protocol

from agentlens.domain import AppResult, TestCaseData


@dataclass(frozen=True)
class AdapterContext:
    seed: int = 0
    attempt: int = 0  # retry attempt inside one run (0 = first try)
    run_attempt: int = 1  # how many times the experiment itself has been executed
    application_name: str = ""
    model: str = ""
    timeout_ms: int = 30000


class Adapter(Protocol):
    app_type: str

    def invoke(self, case: TestCaseData, ctx: AdapterContext) -> AppResult: ...


def unit(seed: int, salt: str, case_id: str, tag: str = "") -> float:
    """Deterministic uniform draw in [0, 1) from (seed, salt, case, tag). No wall clock, no `random`."""
    h = hashlib.sha256(f"{seed}|{salt}|{case_id}|{tag}".encode()).hexdigest()
    return int(h[:12], 16) / 16**12


def pick(seed: int, salt: str, case_id: str, n: int, tag: str = "mode") -> int:
    return int(unit(seed, salt, case_id, tag) * n) % n


def est_tokens(text: str) -> int:
    return max(1, round(len(text.split()) * 1.3))


class Timeline:
    """Builds sequential simulated step timings; the total becomes the case latency."""

    def __init__(self) -> None:
        self.cursor = 0

    def span(self, ms: int) -> tuple[int, int]:
        start = self.cursor
        self.cursor += max(int(ms), 0)
        return start, max(int(ms), 0)


def common_params(params: dict[str, Any]) -> dict[str, Any]:
    return {"accuracy": float(params.get("accuracy", 0.8)), "base_latency_ms": int(params.get("base_latency_ms", 50)),
            "latency_factor": float(params.get("latency_factor", 1.0))}
