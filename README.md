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

## Operación y documentación

- Backup / restauración de la base: `backend/scripts/backup.sh backup|restore ARCHIVO`
  (SQLite o PostgreSQL según `FINANZAS_DATABASE_URL`; detener la app antes de restaurar).
- Decisiones de arquitectura: [`docs/adr/`](docs/adr/README.md).
- Cambios por versión: [`CHANGELOG.md`](CHANGELOG.md).

## Features

| # | Feature | Spec |
|---|---|---|
| 001 | Registro de transacciones y saldos por cuenta | [specs/001-account-transactions](specs/001-account-transactions/spec.md) |
