# Backend API (FastAPI + uv). Local/dev image for docker-compose; serves on :8000.
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"

WORKDIR /app
# Dependencies first (cached layer), then the app.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN uv sync --locked --no-dev

RUN useradd --create-home app
USER app
EXPOSE 8000
# Only serves: migrations run apart (docker-compose `command:` locally, a Cloud Run Job in
# production; specs/004 research R6).
CMD ["fastapi", "run", "src/finanzas/main.py", "--host", "0.0.0.0", "--port", "8000"]
