# syntax=docker/dockerfile:1.7
# Used for both the API (`backend`) and the Celery `worker`; only the command differs.
# Build context: repository root.   docker build -f docker/backend.Dockerfile .
FROM python:3.12.16-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# Exact, hash-stable dependency set (generated with `uv pip compile`, see docker/README.md).
COPY docker/requirements.backend.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

COPY backend/pyproject.toml /app/pyproject.toml
COPY backend/agentlens /app/agentlens
RUN pip install --no-deps .

RUN useradd --system --uid 10001 --create-home agentlens
USER agentlens

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "agentlens.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
