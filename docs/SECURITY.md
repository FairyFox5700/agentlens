# Security

## Authentication and tenancy
* API keys are random (`al_` + 256-bit urlsafe), stored only as SHA-256 hashes with a short prefix; revoked keys are rejected; every `/api` and `/v1` route requires a key (tested route-by-route).
* Every query filters by the key's `org_id`; foreign IDs return `404`, not `403`.

## Frontend
* `AGENTLENS_API_KEY` and `AGENTLENS_API_URL` are **server-side** env vars (no `NEXT_PUBLIC_` prefix), read at request time by the Next.js proxy; they are not in the client bundle or the Docker image. `.env*` is git-ignored; only `.env.example` files are committed.
* The proxy: allows `GET`/`POST` only, validates path segments (rejects `..`), only reaches `/api/**` on the configured backend, never echoes the key, times out after 30 s, and returns `503 api_key_not_configured` instead of falling back to any default key.
* `/api/status` exposes only whether a key is configured.
* React escapes all rendered values; there is no `dangerouslySetInnerHTML`. Span attributes are rendered as JSON text.
* Not implemented: end-user login/RBAC. The UI acts as the single tenant of the configured key; deploy behind your own auth/ingress (e.g. SSO proxy) for multi-user access.

## Data protection
* Content capture is off by default; when enabled, PII/secrets are redacted before storage (also in span events).
* Retention purge: `AGENTLENS_RETENTION_DAYS`.
* Alert webhooks send metric name/value/threshold only, never API keys; webhook failures are recorded, not raised.
* Datasets are immutable and content-hashed; audit events record mutations.

## Containers and supply chain
* Base images and Python/Node dependencies are version-pinned (`docker/requirements.backend*.txt`, `frontend/package-lock.json`, image tags in compose).
* Backend and frontend containers run as non-root.
* Compose defaults (`POSTGRES_PASSWORD`) are for local use only; change them and do not publish Postgres/Redis ports (they are not published).
* CI uses `npm ci` and pinned requirement files.

## Known limitations
* No TLS termination in compose; put a reverse proxy in front for non-local use.
* Content-security-policy headers are not configured on the frontend.
* Dependency vulnerability scanning is not part of CI yet.
