# Finanzas

Aplicación personal para registrar cuentas, ingresos, gastos y transferencias, y consultar
saldos e historial por cuenta.

- **Backend**: Python 3.13 · FastAPI · SQLAlchemy · Alembic (`backend/`)
- **Frontend**: React · TypeScript · Vite · TanStack Query (`frontend/`)
- **Proceso**: Spec-Driven Development con [spec-kit](https://github.com/github/spec-kit);
  principios en [`.specify/memory/constitution.md`](.specify/memory/constitution.md)

## Desarrollo

Requisitos: [uv](https://docs.astral.sh/uv/), Node.js 22+ y pnpm, Docker (opcional, para tests
contra PostgreSQL).

Guía completa de setup, quality gates y validación:
[specs/001-account-transactions/quickstart.md](specs/001-account-transactions/quickstart.md).

```bash
# Backend
cd backend && cp .env.example .env && uv sync && uv run alembic upgrade head
uv run fastapi dev src/finanzas/main.py

# Frontend
cd frontend && pnpm install && pnpm dev
```

O todo en contenedores (PostgreSQL + backend + frontend + Phoenix):

```bash
docker compose up --build   # app en http://localhost:5173, Phoenix en http://localhost:6006
```

### Registro por voz (opcional)

Viene apagado (`disabled`): sin configurarlo, el endpoint responde 503 y el resto de la app
funciona igual. Para habilitarlo, en `backend/.env`:

```dotenv
FINANZAS_STT_PROVIDER=openai
FINANZAS_LLM_PROVIDER=openai
FINANZAS_OPENAI_API_KEY=sk-...   # key de desarrollo con límite mensual; nunca commitear
# FINANZAS_OTEL_ENDPOINT=http://localhost:6006/v1/traces   # trazas en Phoenix (opcional)
```

Variables, límites y validación manual:
[specs/002-voice-entries/quickstart.md](specs/002-voice-entries/quickstart.md). Los tests
nunca leen `.env` ni llaman a OpenAI.

## Operación y documentación

- Backup / restauración de la base: `backend/scripts/backup.sh backup|restore ARCHIVO`
  (SQLite o PostgreSQL según `FINANZAS_DATABASE_URL`; detener la app antes de restaurar).
- Decisiones de arquitectura: [`docs/adr/`](docs/adr/README.md).
- Próximas features: [`docs/roadmap.md`](docs/roadmap.md).
- Cambios por versión: [`CHANGELOG.md`](CHANGELOG.md).

## Features

| # | Feature | Spec |
|---|---|---|
| 001 | Registro de transacciones y saldos por cuenta | [specs/001-account-transactions](specs/001-account-transactions/spec.md) |
| 002 | Registro de movimientos por voz | [specs/002-voice-entries](specs/002-voice-entries/spec.md) |
