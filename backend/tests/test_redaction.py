"""Privacy: PII/secret redaction and content capture policy."""
import pytest

from agentlens.privacy import CONTENT_ATTRIBUTE_KEYS, redact_text, redact_value, sanitize_attributes


@pytest.mark.parametrize("raw,needle", [
    ("contact me at jane.doe@example.com now", "jane.doe@example.com"),
    ("call +49 170 1234567 please", "170 1234567"),
    ("call (415) 555-0132", "555-0132"),
    ("card 4111 1111 1111 1111 ok", "4111 1111 1111 1111"),
    ("card 4111-1111-1111-1111 ok", "4111-1111-1111-1111"),
    ("ssn 123-45-6789", "123-45-6789"),
    ("ip 192.168.10.44 seen", "192.168.10.44"),
    ("key sk-abcdefghijklmnopqrstuvwxyz123456", "sk-abcdefghijklmnopqrstuvwxyz123456"),
    ("Authorization: Bearer abc.def.ghi123456", "abc.def.ghi123456"),
    ("aws AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
    ("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U", "eyJhbGciOiJIUzI1NiJ9"),
    ("iban DE89 3704 0044 0532 0130 00", "3704 0044 0532 0130 00"),
])
def test_redact_text_removes_pii(raw, needle):
    out = redact_text(raw)
    assert needle not in out
    assert "[REDACTED" in out


def test_non_pii_preserved():
    s = "Order A1 total is 120 euros and arrives in 3 days"
    assert redact_text(s) == s


def test_luhn_invalid_number_not_treated_as_card():
    assert "[REDACTED:card]" not in redact_text("ref 1234 5678 9012 3456")


def test_redact_value_recursive_and_nonmutating():
    src = {"a": ["mail bob@x.io"], "b": {"password": "hunter2", "note": "hi"}, "n": 5}
    out = redact_value(src)
    assert out["a"][0] == "mail [REDACTED:email]"
    assert out["b"]["password"] == "[REDACTED:secret]" and out["b"]["note"] == "hi" and out["n"] == 5
    assert src["b"]["password"] == "hunter2"


@pytest.mark.parametrize("key", ["api_key", "Authorization", "x-api-key", "client_secret", "access_token", "password"])
def test_secret_named_keys_always_redacted(key):
    assert redact_value({key: "value123"})[key] == "[REDACTED:secret]"


def test_idempotent():
    once = redact_text("mail a@b.co")
    assert redact_text(once) == once


def test_extra_patterns():
    assert redact_text("order ZX-998877", extra_patterns=[r"ZX-\d+"]) == "order [REDACTED:custom]"


def test_sanitize_drops_content_by_default():
    attrs = {"gen_ai.prompt": "my secret prompt", "gen_ai.completion": "answer", "gen_ai.request.model": "m",
             "gen_ai.input.messages": [{"role": "user", "content": "hi"}], "input.value": "x", "tool.arguments": "{}"}
    out, dropped = sanitize_attributes(attrs, capture_content=False)
    assert out == {"gen_ai.request.model": "m"}
    assert sorted(dropped) == sorted(k for k in attrs if k in CONTENT_ATTRIBUTE_KEYS)


def test_sanitize_keeps_and_redacts_content_when_enabled():
    attrs = {"gen_ai.prompt": "mail me at a@b.co", "gen_ai.request.model": "m"}
    out, dropped = sanitize_attributes(attrs, capture_content=True)
    assert out["gen_ai.prompt"] == "mail me at [REDACTED:email]" and dropped == []


def test_sanitize_redacts_pii_in_non_content_attributes():
    out, _ = sanitize_attributes({"user.email": "a@b.co", "http.url": "https://x.io?token=abc"}, capture_content=False)
    assert out["user.email"] == "[REDACTED:email]"
