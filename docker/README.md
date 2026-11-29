# docker/

| File | Purpose |
| --- | --- |
| `backend.Dockerfile` | API and Celery worker image (same image, different command) |
| `requirements.backend.txt` | Fully pinned runtime dependencies of `backend/pyproject.toml` |
| `requirements.backend-dev.txt` | Same, plus the `dev` extra (pytest, ruff, mypy) used by CI |
| `otel-collector.yaml` | OpenTelemetry Collector pipeline (OTLP in, AgentLens + Prometheus out) |
| `prometheus.yml` | Prometheus scrape configuration |

Regenerate the pins after changing `backend/pyproject.toml`:

```bash
uv pip compile backend/pyproject.toml --python-version 3.12 --no-header --no-annotate -o docker/requirements.backend.txt
uv pip compile backend/pyproject.toml --extra dev --python-version 3.12 --no-header --no-annotate -o docker/requirements.backend-dev.txt
```
