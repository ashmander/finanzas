# Implementation Plan: Registro de Transacciones y Saldos por Cuenta

**Branch**: `001-account-transactions` | **Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-account-transactions/spec.md`

## Summary

Primera feature del producto: usuarios autenticados crean cuentas (con moneda y saldo inicial),
registran ingresos/gastos inmutables (corrección vía reverso), transfieren entre cuentas de la
misma moneda y consultan saldos actuales, saldo a una fecha e historial con saldo corrido.
Enfoque: monolito modular FastAPI (dominio puro + SQLAlchemy) con dinero en enteros de unidades
menores y saldos **derivados** (nunca almacenados), frontend React consumiendo un cliente
generado desde OpenAPI. Detalle en [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript 5.x strict (frontend)

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy 2.x (sync), Alembic, argon2-cffi,
structlog, slowapi · React 19, Vite, React Router, TanStack Query, React Hook Form + Zod,
openapi-typescript + openapi-fetch, Tailwind CSS

**Storage**: SQLite (dev, WAL + foreign keys) · PostgreSQL 17 (CI integración y producción)

**Testing**: pytest, pytest-cov, hypothesis, Schemathesis (contrato), Testcontainers ·
Vitest + Testing Library, Playwright (E2E)

**Target Platform**: servidor Linux (contenedor) + navegadores modernos escritorio/móvil

**Project Type**: web application (backend API + frontend SPA)

**Performance Goals**: resumen e historial < 1 s con 5.000 transacciones por cuenta (SC-003);
registro de gasto en < 20 s de interacción (SC-001)

**Constraints**: exactitud al centavo (SC-002); transacciones inmutables; sin datos
financieros en logs; montos como string en la API

**Scale/Scope**: uso personal, decenas de usuarios, ≤ 50k transacciones por usuario,
~6 pantallas (login/registro, resumen, cuentas, historial, formulario transacción, transferencia)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio | Cumplimiento en este plan | Estado |
|---|---|---|
| I. Integridad Financiera | `Money` con `Decimal`, DB en enteros minor units, moneda ISO 4217 obligatoria, sin redondeo silencioso, transacciones append-only con reversos, saldos derivados, `recorded_at` UTC | ✅ |
| II. Test-First | Tareas ordenadas test → impl; unit (dominio), integración (repos SQLite + PostgreSQL), contrato (Schemathesis), E2E (Playwright); propiedades con Hypothesis; cobertura 90% dominio / 80% global | ✅ |
| III. Capas / Dominio aislado | `domain` sin imports de framework; `application` casos de uso con puertos; `infrastructure` SQLAlchemy; `api` FastAPI. Frontend: componentes / hooks de query / cliente generado | ✅ |
| IV. Contrato primero | [contracts/openapi.yaml](./contracts/openapi.yaml), `/api/v1`, RFC 9457, cliente TS generado | ✅ |
| V. Seguridad | Argon2id, sesión HttpOnly + CSRF, rate limit login, aislamiento por `user_id` (404 en ajenos), secretos por env, `pip-audit`/`pnpm audit` | ✅ |
| VI. Tipado / calidad | `mypy --strict`, ruff, TS strict, ESLint/Prettier, pre-commit | ✅ |
| VII. Observabilidad | structlog JSON + `request_id`, `/health`, errores de dominio tipados → Problem Details, 500 genérico | ✅ |
| VIII. Simplicidad | Monolito, SQLAlchemy sync, sin caché de saldos ni snapshots, sin event sourcing | ✅ |

**Resultado pre-research**: PASS. **Re-check post-diseño**: PASS — data model y contrato no
introducen violaciones; única decisión estructural relevante (mover el paquete Python a
`backend/`) está documentada abajo y no añade proyectos fuera de lo permitido.

## Project Structure

### Documentation (this feature)

```text
specs/001-account-transactions/
├── plan.md              # This file
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   └── openapi.yaml     # Phase 1
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
backend/
├── pyproject.toml                 # movido desde la raíz
├── alembic.ini
├── .env.example
├── migrations/                    # Alembic (incluye seed de categorías del sistema)
├── src/finanzas/
│   ├── main.py                    # app factory, middlewares, routers
│   ├── config.py                  # settings desde env
│   ├── domain/                    # SIN dependencias de framework
│   │   ├── money.py               # Currency, Money
│   │   ├── accounts.py            # Account, AccountType, reglas
│   │   ├── transactions.py        # Transaction, Transfer, reversos
│   │   ├── categories.py
│   │   ├── errors.py              # errores de dominio tipados
│   │   └── ports.py               # interfaces de repositorios, Clock
│   ├── application/               # casos de uso
│   │   ├── accounts.py
│   │   ├── transactions.py
│   │   ├── transfers.py
│   │   ├── balances.py
│   │   └── auth.py
│   ├── infrastructure/
│   │   ├── db.py                  # engine, session, pragmas SQLite
│   │   ├── models.py              # ORM SQLAlchemy
│   │   ├── repositories.py
│   │   └── security.py            # Argon2, tokens de sesión
│   └── api/
│       ├── deps.py                # current_user, csrf, uow
│       ├── errors.py              # mapeo dominio → RFC 9457
│       ├── schemas.py             # Pydantic request/response
│       └── routes/{auth,accounts,transactions,transfers,categories,summary,currencies,health}.py
└── tests/
    ├── unit/                      # dominio + casos de uso con fakes
    ├── integration/               # repos + API contra SQLite y PostgreSQL
    ├── contract/                  # Schemathesis vs contracts/openapi.yaml
    ├── property/                  # Hypothesis (SC-002)
    └── perf/                      # rendimiento (SC-003)

frontend/
├── package.json
├── vite.config.ts
├── src/
│   ├── api/                       # cliente generado (openapi-typescript) + wrapper fetch/CSRF
│   ├── features/
│   │   ├── auth/
│   │   ├── accounts/              # lista, formulario, archivar
│   │   ├── transactions/          # formulario, historial, anular
│   │   ├── transfers/
│   │   └── summary/
│   ├── lib/money.ts               # formateo Intl (es-CO), parseo de strings
│   ├── components/                # UI compartida
│   └── routes.tsx
└── tests/
    ├── unit/                      # Vitest + Testing Library
    └── e2e/                       # Playwright (escenarios de quickstart)
```

**Structure Decision**: web application con `backend/` y `frontend/`. El `pyproject.toml` y
`src/finanzas/` actuales en la raíz se mueven a `backend/` para que cada app tenga su propio
toolchain (uv / pnpm) y CI independiente.

## Complexity Tracking

Sin violaciones de la constitución que justificar.
