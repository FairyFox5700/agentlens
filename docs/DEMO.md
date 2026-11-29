# Demo

The demo populates AgentLens with the **seeded 120-case corpus** (40 LLM / 40 RAG / 40 agent) run against deterministic mock applications: a healthy baseline (accuracy 1.0) and a degraded candidate (accuracy 0.4) per application type. Everything is labelled `seeded_demo` in the UI; nothing is passed off as live.

## 1. Start the stack

```bash
cp .env.example .env            # set AGENTLENS_API_KEY
docker compose up --build -d
```
Open http://localhost:3000. With an empty database every page shows an empty state and the dashboard shows "No evaluation data yet".

## 2. Seed the demo data (HTTP only)

```bash
export AGENTLENS_API_KEY=...    # same key
python scripts/seed_demo.py --api-url http://localhost:8000
```
The script needs the backend package for the seed corpus (`pip install -e backend --no-deps`). It creates 3 datasets, 6 experiments, waits for completion and prints the resulting regression reports. It is idempotent per dataset name (existing datasets are reused; experiments get a new run suffix).

## 3. Walk through

1. **Dashboard** – banner says *Seeded demo*; cards come from `/api/dashboard/summary`; cost shows "Not configured" unless backend pricing is set.
2. **Experiments** – open the degraded RAG candidate: metrics table, per-case results (filter *Failed only*, expand a case to see score reasoning and evidence).
3. **Comparison** (`Compare to baseline`) – verdict *regression*, significant `exact_match`/`hallucination` drops, flipped cases, config diff (`params.accuracy 1 → 0.4`).
4. **Regression center** – list of stored reports; open one.
5. **Traces** – filter `status=error`; open an agent trace: waterfall/tree, root-cause banner (failing tool and responsible agent), linked evaluation.
6. **Alerts** – add a rule `experiment_pass_rate < 0.9` (min samples 1), *Evaluate rules now*, then resolve the alert.
7. **Live data** – instrument a real app (see [OBSERVABILITY](OBSERVABILITY.md)); the dashboard turns *Mixed* as soon as live traces arrive.

## Optional: ingestion smoke test

```bash
curl -X POST http://localhost:8000/v1/traces/ingest -H "X-API-Key: $AGENTLENS_API_KEY" -H 'content-type: application/json' -d '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"smoke"}}]},"scopeSpans":[{"spans":[{"traceId":"0af7651916cd43dd8448eb211c80319c","spanId":"00f067aa0ba902b7","name":"smoke","startTimeUnixNano":"1760000000000000000","endTimeUnixNano":"1760000000500000000","status":{"code":1}}]}]}]}'
```
The backend labels ingested traces `live`, so this hand-made trace will appear as live data and flip the dashboard to *Mixed*. Use a throw-away database if that matters.

## Without Docker

See "Quick start (local development)" in the [README](../README.md): SQLite + in-process execution, no Redis.


## Verified run

Executed against a real `uvicorn` process (SQLite file DB, `AGENTLENS_EXECUTION_MODE=inline`, no Docker/Redis) with
`python -m agentlens.demo --base-url http://127.0.0.1:8000 --api-key <key> --type agent|rag`, which uses only the public HTTP API:
`POST /api/demo/seed` → baseline experiment (accuracy 1.0) → degraded candidate (accuracy 0.4, `baseline_experiment_id` set) →
`GET /comparison` → `GET /api/regressions` → `GET /api/traces/{id}` → `GET /api/dashboard/summary`. Before seeding the dashboard
returned `data_source: empty`, zero counts and `null` averages.

| | agent workflows | RAG |
| --- | --- | --- |
| dataset id | `53fabb5f-f8ff-46fe-83f3-251aaa47f39d` (v1, 40 cases) | `e4604d28-3341-43a5-8579-8278930c05de` (v1, 40 cases) |
| baseline experiment | `bce91b68-1305-41b1-9787-5ae106b06b01` | `12564053-485b-4829-bec2-61fe274a3398` |
| degraded candidate | `283b64f3-ee9a-4bc5-b1de-d80d01013f7a` | `9f8737d6-5a62-47d0-95df-f0d7b174ed1c` |
| regression report | `032137ba-9dfb-49ce-80c3-8251944b53b2` | `39a5f291-2d42-494e-a0b6-8792b2610853` |
| verdict / severity | `regression` / `critical` | `regression` / `critical` |
| pass_rate baseline → candidate | 1.0 → 0.5 | 1.0 → 0.425 |
| hallucination rate | n/a (agent metrics) | 0.0 → 0.475 |
| pass→fail flips | 20 of 40 | 23 of 40 |
| failing trace | `0a4472c661faefd2e5a9d1153a3a2475` (9 spans) | `7f5c21e2959c577a3dd12508a9d91a65` (3 spans) |
| root cause | tool `crm_lookup` (UpstreamError), agent `lead-agent` | evaluation-gate failure on span `eval rag_001` (no tool error: the RAG answer was wrong, not a crash) |

Dashboard after both runs: `data_source=seeded_demo`, 4 experiments, 160 traces (46 error), `regression_count=2`, `avg_quality_score=0.73125`, `hallucination_rate=0.2375`, `llm_requests=240`. All figures are derived from persisted rows and labelled `seeded_demo`. Mock scores demonstrate the platform, they are not model benchmarks.
