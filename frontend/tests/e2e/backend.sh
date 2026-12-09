#!/usr/bin/env bash
# Isolated backend for local e2e runs (Playwright starts it; CI starts its own, see ci.yml).
# Own SQLite file in a temp folder, and no backend/.env: settings come only from the
# environment, as in CI. The docker compose database is never touched.
set -euo pipefail

backend="$(cd "$(dirname "$0")/../../../backend" && pwd)"
work="$(mktemp -d)"
cd "$work" # no .env here

export FINANZAS_ENV=test
export FINANZAS_DATABASE_URL="sqlite:///${work}/e2e.db"

uv run --project "$backend" alembic -c "$backend/alembic.ini" upgrade head
exec uv run --project "$backend" fastapi run "$backend/src/finanzas/main.py" --port "${E2E_API_PORT:-8001}"
