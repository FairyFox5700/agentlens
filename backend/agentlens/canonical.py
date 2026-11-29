"""Canonical JSON + content hashing (sorted keys, compact separators, NFC strings)."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any


def _nfc(o: Any) -> Any:
    if isinstance(o, str):
        return unicodedata.normalize("NFC", o)
    if isinstance(o, dict):
        return {unicodedata.normalize("NFC", str(k)): _nfc(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_nfc(v) for v in o]
    return o


def canonical_json(o: Any) -> str:
    return json.dumps(_nfc(o), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(o: Any) -> str:
    return hashlib.sha256(canonical_json(o).encode("utf-8")).hexdigest()
