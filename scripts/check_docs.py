#!/usr/bin/env python3
"""Documentation consistency checks (stdlib only). Exits non-zero on any problem.

* required docs and diagrams exist and are non-trivial
* relative markdown links resolve
* every diagrams/*.mmd starts with a valid Mermaid diagram keyword and is embedded verbatim in at least one doc
* docker-compose.yml defines the required services and pins image tags (no :latest)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_DOCS = ["README.md", "docs/ARCHITECTURE.md", "docs/EVALUATION_GUIDE.md", "docs/METRICS.md", "docs/API.md",
                 "docs/DATA_MODEL.md", "docs/OBSERVABILITY.md", "docs/SECURITY.md", "docs/DEMO.md"]
MERMAID_KEYWORDS = ("flowchart", "graph", "sequenceDiagram", "erDiagram", "classDiagram", "stateDiagram")
REQUIRED_SERVICES = {"postgres", "redis", "backend", "worker", "frontend", "otel-collector", "prometheus"}
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def check() -> list[str]:
    errors: list[str] = []
    docs = {p: (ROOT / p) for p in REQUIRED_DOCS}
    for p, f in docs.items():
        if not f.is_file():
            errors.append(f"missing {p}")
        elif len(f.read_text(encoding="utf-8")) < 400:
            errors.append(f"{p} is suspiciously short")
    all_md = [f for f in docs.values() if f.is_file()]
    corpus = "\n".join(f.read_text(encoding="utf-8") for f in all_md)

    for f in all_md:
        text = re.sub(r"```.*?```", "", f.read_text(encoding="utf-8"), flags=re.S)
        for target in LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            path = target.split("#", 1)[0]
            if path and not (f.parent / path).resolve().exists():
                errors.append(f"{f.relative_to(ROOT)}: broken link {target}")

    mmds = sorted((ROOT / "diagrams").glob("*.mmd"))
    if len(mmds) < 5:
        errors.append("expected at least 5 diagrams/*.mmd")
    for m in mmds:
        body = m.read_text(encoding="utf-8")
        if not body.lstrip().startswith(MERMAID_KEYWORDS):
            errors.append(f"{m.name}: does not start with a Mermaid diagram keyword")
        if body.strip() not in corpus:
            errors.append(f"{m.name}: not embedded in any doc (docs drifted from diagrams/)")

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    services = set(re.findall(r"^  ([a-z][a-z0-9-]*):\s*$", compose.split("\nvolumes:")[0].split("\nservices:")[1], flags=re.M))
    missing = REQUIRED_SERVICES - services
    if missing:
        errors.append(f"docker-compose.yml missing services: {sorted(missing)}")
    for img in re.findall(r"^\s+image:\s*(\S+)", compose, flags=re.M):
        if img.endswith(":latest") or ":" not in img:
            errors.append(f"unpinned image: {img}")
    return errors


if __name__ == "__main__":
    errs = check()
    for e in errs:
        print("ERROR:", e)
    print("docs OK" if not errs else f"{len(errs)} problem(s)")
    sys.exit(1 if errs else 0)
