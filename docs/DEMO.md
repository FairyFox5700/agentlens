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
