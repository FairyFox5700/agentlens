#!/usr/bin/env python3
"""Seed AgentLens with the labelled demo corpus through the public HTTP API only.

Creates the 3 seed datasets (source=seeded_demo) and, per application type, a healthy baseline and a degraded
candidate experiment (source=seeded_demo), runs them and prints the resulting regression verdicts.
Nothing is written to the database directly, so tenant scoping, validation and labelling apply as usual.

Requires `agentlens.seed` from the backend package (pip install -e backend --no-deps) for the corpus.
Usage: AGENTLENS_API_KEY=... python scripts/seed_demo.py [--api-url http://localhost:8000]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

PLAN = [  # (application_type, seed file key, adapter)
    ("llm", "llm_basic", "mock-llm"),
    ("rag", "rag_support", "mock-rag"),
    ("agent", "agent_workflows", "mock-agent"),
]
HEALTHY, DEGRADED = 1.0, 0.4


class Api:
    def __init__(self, base: str, key: str) -> None:
        self.base, self.key = base.rstrip("/"), key

    def call(self, method: str, path: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"X-API-Key": self.key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            raise SystemExit(f"{method} {path} -> HTTP {e.code}: {detail}") from None
        except urllib.error.URLError as e:
            raise SystemExit(f"cannot reach {self.base}: {e.reason}") from None


def ensure_dataset(api: Api, app_type: str, seed_name: str) -> dict[str, Any]:
    from agentlens.seed import load_seed  # backend package provides the corpus

    name = f"seed-{seed_name}"
    existing = api.call("GET", f"/api/datasets?application_type={app_type}&limit=200")["items"]
    for d in existing:
        if d["name"] == name:
            print(f"reusing dataset {name} ({d['id']})")
            return d
    d = api.call("POST", "/api/datasets", {"name": name, "application_type": app_type, "cases": load_seed(seed_name),
                                           "source": "seeded_demo", "description": "Seeded demo corpus (not live data)"})
    print(f"created dataset {name} ({d['id']}, {d['case_count']} cases)")
    return d


def run_experiment(api: Api, ds: dict[str, Any], adapter: str, accuracy: float, label: str, baseline: str | None,
                   suffix: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": f"{ds['name']}-{label}-{suffix}", "dataset_id": ds["id"], "seed": 7, "source": "seeded_demo",
        "application": {"adapter": adapter, "label": f"{adapter}-{accuracy}", "model": "mock-model",
                        "prompt_version": "p1", "params": {"accuracy": accuracy}},
    }
    if baseline:
        body["baseline_experiment_id"] = baseline
    e = api.call("POST", "/api/experiments", body)
    api.call("POST", f"/api/experiments/{e['id']}/run")
    for _ in range(120):
        e = api.call("GET", f"/api/experiments/{e['id']}")
        if e["status"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(1)
    print(f"  {e['name']}: {e['status']} ({e['completed_cases']}/{e['total_cases']} cases)")
    return e


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api-url", default=os.environ.get("AGENTLENS_API_URL", "http://localhost:8000"))
    args = ap.parse_args()
    key = os.environ.get("AGENTLENS_API_KEY")
    if not key:
        print("AGENTLENS_API_KEY is not set", file=sys.stderr)
        return 2
    api = Api(args.api_url, key)
    suffix = uuid.uuid4().hex[:6]
    for app_type, seed_name, adapter in PLAN:
        ds = ensure_dataset(api, app_type, seed_name)
        base = run_experiment(api, ds, adapter, HEALTHY, "baseline", None, suffix)
        cand = run_experiment(api, ds, adapter, DEGRADED, "degraded", base["id"], suffix)
        if cand["status"] == "completed":
            rep = api.call("GET", f"/api/experiments/{cand['id']}/comparison")
            print(f"  verdict[{app_type}]: {rep['verdict']} ({rep['severity']}), "
                  f"{rep['flips']['pass_to_fail']} cases flipped pass->fail")
    print("done. Open the UI; all seeded data is labelled 'seeded_demo'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
