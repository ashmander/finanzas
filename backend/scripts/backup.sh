#!/usr/bin/env bash
# Backup / restore the Finanzas database (SQLite or PostgreSQL).
#
#   scripts/backup.sh backup  backups/finanzas-$(date +%F).db
#   scripts/backup.sh restore backups/finanzas-2026-12-04.db   # stop the app first
#
# Uses FINANZAS_DATABASE_URL (or backend/.env), like the app. Extra flags are passed through,
# e.g. --database-url URL.
set -euo pipefail

cd "$(dirname "$0")/.."
exec uv run python -m finanzas.ops.backup "$@"
