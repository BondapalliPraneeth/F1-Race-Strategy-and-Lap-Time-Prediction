# Deployment

## Local (no Docker)

```bash
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt -r requirements-dev.txt   # Linux/mac: .venv/bin/pip
export F1_DATABASE_URL=sqlite:///data/dev.db            # or a PostgreSQL URL
python -m app.cli migrate
python -m app.cli ingest --season 2024                 # one season per call; slow, polite, cached; re-runnable
python -m app.cli train --test-races 4
uvicorn app.main:app --port 8000
cd ../frontend && npm ci && npm run dev                 # http://localhost:5173 (proxies /api)
```

## Docker Compose

```bash
cp .env.example .env
docker compose up --build            # db (postgres 16), backend (runs migrations), frontend on :8080
docker compose --profile tools run --rm ingest    # load data into PostgreSQL
docker compose --profile tools run --rm train     # train + register a model
```
Open http://localhost:8080. nginx serves the SPA and proxies `/api` to the backend.

## Configuration (environment, prefix `F1_`)

| Variable | Meaning |
|---|---|
| `F1_DATABASE_URL` | SQLAlchemy URL (`postgresql+psycopg://…` or `sqlite:///…`) |
| `F1_ARTIFACTS_DIR` | where model artifacts are stored (mount a volume) |
| `F1_LOG_LEVEL`, `F1_LOG_JSON` | logging |
| `POSTGRES_*` | compose database credentials (`.env.example`) |

Secrets are never committed; `.env` is git-ignored.

## Operations notes

* Migrations run at backend container start (`python -m app.cli migrate`).
* Model artifacts are files plus a `model_versions` row (the newest trained version becomes active).
* Health: `GET /api/health`. Logs are structured (JSON when `F1_LOG_JSON=true`).
* CI (`.github/workflows/ci.yml`): lint/type/test on PostgreSQL, frontend build/test, Playwright E2E, compose smoke test.

## Neon + Render (hosted)

1. **Database (Neon):** create a project, copy the **direct** (non-pooler) connection string and change the scheme to `postgresql+psycopg://`, keeping `?sslmode=require`. Put it in `backend/../.env` (git-ignored) as `F1_DATABASE_URL`; never commit it or paste it in chat.
2. **Schema:** `cd backend && python -m app.cli migrate` (the Render container also runs this on start).
3. **Data and model:** either ingest from scratch, or copy a finished local database in one go:
   ```bash
   F1_SOURCE_URL=sqlite:///data/dev.db F1_TARGET_URL=$F1_DATABASE_URL python scripts/copy_db.py   # add --replace to overwrite
   ```
   The script copies every table in dependency order, fixes Postgres id sequences and embeds each model file into `model_versions.artifact_blob`.
4. **Render API service:** set `F1_DATABASE_URL` (same value) and `F1_CORS_ORIGINS` (the frontend origin, no trailing slash). The model is loaded from the database copy when the file is not on disk, so no persistent disk is needed. After retraining, re-run the copy with `--replace` (or train directly against Neon).
5. Neon free computes suspend when idle; the first request after a pause is slower.

## Cloudflare (frontend) + Render (API)

In the Cloudflare Workers/Pages project settings:
* **Build command:** `cd frontend && npm ci && npm run build`
* **Deploy command:** `npx wrangler deploy` (reads the repo-root `wrangler.jsonc`, which serves `frontend/dist` with SPA routing)
* **Build variable:** `VITE_API_URL` = your Render API origin, e.g. `https://f1-strategy-api-xo8x.onrender.com` (no trailing slash). It is baked in at build time, so change it and redeploy to repoint.
On the Render API service set `F1_CORS_ORIGINS` to the Cloudflare site origin (comma-separate several; a trailing slash is ignored).
