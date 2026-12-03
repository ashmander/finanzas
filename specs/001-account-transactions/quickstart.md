# Quickstart: Validación de la feature 001-account-transactions

Guía para levantar el proyecto y comprobar de punta a punta que la feature funciona.
Contrato: [contracts/openapi.yaml](./contracts/openapi.yaml) · Modelo: [data-model.md](./data-model.md).

## Prerrequisitos

- `uv` (Python 3.13), Node.js 22 LTS + `pnpm`, Docker (solo para tests contra PostgreSQL).

## Setup

```bash
# Backend
cd backend
cp .env.example .env
uv sync
uv run alembic upgrade head          # crea esquema y categorías del sistema
uv run fastapi dev src/finanzas/main.py   # http://localhost:8000/api/v1/docs

# Frontend (otra terminal)
cd frontend
pnpm install
pnpm gen:api                          # genera tipos desde OpenAPI
pnpm dev                              # http://localhost:5173
```

## Quality gates (deben pasar)

```bash
cd backend  && uv run ruff check . && uv run ruff format --check . && uv run mypy --strict src \
            && uv run pytest --cov --cov-fail-under=80 && uv run pip-audit
cd frontend && pnpm lint && pnpm typecheck && pnpm test --coverage && pnpm build
pnpm --dir frontend e2e               # Playwright, con backend corriendo
```

## Escenarios de validación manual

| # | Historia | Pasos | Resultado esperado |
|---|---|---|---|
| 1 | US1 | Registrarse, iniciar sesión, crear "Bancolombia Ahorros" (ahorros, COP, 1.200.000) | Cuenta listada con saldo $1.200.000 |
| 2 | US1 | Crear otra cuenta "bancolombia ahorros" | Error de nombre duplicado (409) |
| 3 | US2 | Registrar gasto 25.500 "Mercado" (Alimentación) | Saldo $1.174.500; aparece en historial |
| 4 | US2 | Registrar gasto 0, negativo, `"10.001"` (3 decimales) o con fecha de mañana | Rechazado con mensaje por campo (422) |
| 5 | US2 | Anular el gasto del paso 3 | Saldo vuelve a $1.200.000; original "anulada" + reverso visibles |
| 6 | US2 | Anular de nuevo el mismo gasto | Rechazado (409) |
| 7 | US3 | Crear "Efectivo" (COP) y "Cuenta USD" (USD, 100) | Resumen muestra 3 cuentas y totales separados COP / USD |
| 8 | US3 | Registrar ingreso con fecha del mes pasado; filtrar historial por ese mes | Solo aparece esa transacción; saldo de cierre correcto |
| 9 | US4 | Transferir 200.000 de Bancolombia a Efectivo | 1.000.000 / 200.000; transferencia en ambos historiales; resumen COP sin cambio |
| 10 | US4 | Transferir de Bancolombia a Cuenta USD | Rechazado (monedas distintas) |
| 11 | FR-004 | Archivar "Efectivo" e intentar registrar un gasto | Oculta del resumen; registro rechazado |
| 12 | FR-015 | Con un segundo usuario, pedir `GET /accounts/{id}` de una cuenta del primero | 404 |

## Validación de criterios de éxito

- **SC-002**: `uv run pytest -m property` — Hypothesis genera ≥10.000 transacciones aleatorias
  y compara saldo del sistema con suma manual exacta.
- **SC-003**: `uv run pytest -m perf` — siembra 5.000 transacciones; resumen e historial
  responden en < 1 s.
- **SC-001 / SC-004**: prueba de usabilidad manual con escenario 1 + 3 cronometrado.
