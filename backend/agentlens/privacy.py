"""PII/secret redaction and content-capture policy.

Default is metadata-only: prompt/completion/tool I/O attributes are DROPPED unless capture_content is enabled,
and even then every string is passed through the redactor.
"""
from __future__ import annotations

import re
from typing import Any

CONTENT_ATTRIBUTE_KEYS = frozenset({
    "gen_ai.prompt", "gen_ai.completion", "gen_ai.input.messages", "gen_ai.output.messages",
    "gen_ai.system_instructions", "gen_ai.tool.call.arguments", "gen_ai.tool.call.result",
    "input.value", "output.value", "tool.arguments", "tool.result", "llm.prompts", "llm.completions",
    "retrieval.query", "retrieval.documents",
})

_SECRET_KEY = re.compile(
    r"(^|_)(api_?key|authorization|secret|client_secret|access_token|refresh_token|auth_token|token|password|passwd|credentials?)$",
    re.I,
)
_LUHN_CAND = re.compile(r"(?<![\w.])(?:\d[ -]?){13,19}(?![\w])")

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("secret", re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+\b")),
    ("secret", re.compile(r"(?i)\bBearer\s+[\w\-.~+/]+=*")),
    ("secret", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("secret", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("secret", re.compile(r"(?i)\b(?:token|api_?key|secret|password|passwd)=[^\s&]+")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
]
_AFTER_CARD: list[tuple[str, re.Pattern[str]]] = [
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("phone", re.compile(r"(?<![\w])\+\d{1,3}[\s.-]?\d{2,4}[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w)")),
    ("phone", re.compile(r"(?<![\w])\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\w)")),
]


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _sub(stats: dict[str, int] | None, label: str):  # type: ignore[no-untyped-def]
    def repl(m: re.Match[str]) -> str:
        if stats is not None:
            stats["redactions"] = stats.get("redactions", 0) + 1
        text = m.group(0)
        if label == "secret" and "=" in text and not text.lower().startswith("bearer"):
            return text.split("=", 1)[0] + "=[REDACTED:secret]"
        return f"[REDACTED:{label}]"
    return repl


def redact_text(text: str, extra_patterns: list[str] | None = None, stats: dict[str, int] | None = None) -> str:
    out = text
    for label, pat in _PATTERNS:
        out = pat.sub(_sub(stats, label), out)

    def card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            if stats is not None:
                stats["redactions"] = stats.get("redactions", 0) + 1
            return "[REDACTED:card]"
        return m.group(0)

    out = _LUHN_CAND.sub(card, out)
    for label, pat in _AFTER_CARD:
        out = pat.sub(_sub(stats, label), out)
    for extra in extra_patterns or []:
        out = re.sub(extra, _sub(stats, "custom"), out)
    return out


def is_secret_key(key: str) -> bool:
    last = str(key).replace("-", "_").split(".")[-1]
    return bool(_SECRET_KEY.search(last))


def redact_value(value: Any, extra_patterns: list[str] | None = None, stats: dict[str, int] | None = None,
                 key: str | None = None) -> Any:
    """Recursively redact; never mutates the input."""
    if isinstance(value, str):
        if key is not None and is_secret_key(key):
            if stats is not None:
                stats["redactions"] = stats.get("redactions", 0) + 1
            return "[REDACTED:secret]"
        return redact_text(value, extra_patterns, stats)
    if isinstance(value, dict):
        return {k: redact_value(v, extra_patterns, stats, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(v, extra_patterns, stats) for v in value]
    return value


def sanitize_attributes(attrs: dict[str, Any], capture_content: bool, extra_patterns: list[str] | None = None,
                        stats: dict[str, int] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Return (safe_attributes, dropped_content_keys)."""
    out: dict[str, Any] = {}
    dropped: list[str] = []
    for k, v in attrs.items():
        if k in CONTENT_ATTRIBUTE_KEYS and not capture_content:
            dropped.append(k)
            continue
        out[k] = redact_value(v, extra_patterns, stats, key=k)
    return out, dropped
