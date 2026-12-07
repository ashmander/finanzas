# Production image (spec 004 research R3): the API serves the compiled SPA from the same
# origin. Local development keeps using backend/Dockerfile + frontend/Dockerfile (compose).
#   docker build -t finanzas .

# --- 1. SPA ---------------------------------------------------------------------------
FROM node:22-slim AS spa
RUN corepack enable
WORKDIR /frontend
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

# --- 2. API + SPA ---------------------------------------------------------------------
FROM python:3.13-slim

# pg_dump/pg_restore of the same major as the server (Neon, Postgres 17) for the backup job
# (research R15). Debian's own client is older and cannot dump a 17 server.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-common ca-certificates \
    && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
    && apt-get install -y --no-install-recommends postgresql-client-17 \
    && apt-get purge -y --auto-remove postgresql-common \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1

WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/src ./src
RUN uv sync --locked --no-dev

COPY --from=spa /frontend/dist /app/static
ENV FINANZAS_STATIC_DIR=/app/static

RUN useradd --create-home app
USER app
# Cloud Run sets PORT (8080). Migrations run in a separate job (research R6).
EXPOSE 8080
CMD ["sh", "-c", "exec fastapi run src/finanzas/main.py --host 0.0.0.0 --port ${PORT:-8080}"]
