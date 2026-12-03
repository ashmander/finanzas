---

description: "Task list for feature 001-account-transactions"
---

# Tasks: Registro de Transacciones y Saldos por Cuenta

**Input**: Design documents from `/specs/001-account-transactions/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/openapi.yaml, quickstart.md

**Tests**: INCLUIDOS y obligatorios — la constitución (Principio II, Test-First NO NEGOCIABLE)
exige escribir cada test (unitario, integración, componente y E2E) y verlo fallar antes de
implementar.

**Organization**: Tasks grouped by user story; each story is independently testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1 cuentas, US2 ingresos/gastos, US3 saldos/historial, US4 transferencias
- Paths: `backend/src/finanzas/`, `backend/tests/`, `frontend/src/`, `frontend/tests/`
- Citas `data-model.md › Entity.field` remiten a la restricción canónica; no se duplican aquí.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Inicializar backend y frontend según plan.md › Project Structure

- [X] T001 Mover `pyproject.toml` y `src/finanzas/` de la raíz a `backend/` con `git mv`; ajustar `[project.scripts]` y `readme` en backend/pyproject.toml
- [X] T002 Agregar dependencias en backend/pyproject.toml vía `uv add`: fastapi[standard], pydantic-settings, sqlalchemy>=2, alembic, argon2-cffi, structlog, psycopg[binary], uuid-utils (UUID v7); dev: pytest, pytest-cov, hypothesis, schemathesis, testcontainers[postgres], httpx, mypy, ruff, pip-audit
- [X] T003 [P] Configurar ruff (lint+format), `mypy --strict`, pytest (markers `property`, `perf`, `postgres`) y coverage en backend/pyproject.toml
- [X] T004 [P] Crear frontend con Vite React-TS en frontend/ (pnpm) e instalar react-router, @tanstack/react-query, react-hook-form, zod, @hookform/resolvers, openapi-fetch, tailwindcss; dev: openapi-typescript, vitest, @testing-library/react, @playwright/test
- [X] T005 [P] Configurar `strict: true` en frontend/tsconfig.json, ESLint + Prettier, Vitest (frontend/vite.config.ts) y Playwright (frontend/playwright.config.ts); scripts `lint`, `typecheck`, `test`, `e2e`, `gen:api` en frontend/package.json
- [X] T006 [P] Crear .pre-commit-config.yaml en la raíz con ruff, ruff-format, mypy, eslint, prettier
- [X] T007 [P] Crear .github/workflows/ci.yml: job backend (ruff, mypy, pytest con TODOS los markers incluidos `property`, `perf` y `postgres` vía Testcontainers, `--cov-fail-under=80` global y `--cov=finanzas.domain --cov-fail-under=90`, pip-audit) y job frontend (lint, typecheck, vitest coverage ≥80%, build, pnpm audit, Playwright E2E contra backend levantado)
- [X] T008 [P] Actualizar .gitignore (`.env`, `*.db`, `node_modules/`, `coverage/`, `playwright-report/`) y crear backend/.env.example (DATABASE_URL, SECRET settings, CORS_ORIGINS, SESSION_TTL_DAYS=14)
- [X] T009 [P] Escribir README.md raíz con descripción y enlace a specs/001-account-transactions/quickstart.md
- [X] T010 [P] Crear .github/pull_request_template.md con checklist de cumplimiento de los 8 principios de .specify/memory/constitution.md y de los quality gates

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Dinero, persistencia, esquema completo, autenticación, errores, logging y base del frontend

**⚠️ CRITICAL**: Ninguna historia empieza antes de terminar esta fase

### Tests (escribir primero, deben fallar)

- [X] T011 [P] Tests unitarios de Currency y Money (suma/resta misma moneda, `CurrencyMismatchError`, `from_minor`/`to_minor`, rechazo de decimales excedentes, `AmountOutOfRangeError` sobre 999.999.999.999,99, moneda no soportada) en backend/tests/unit/domain/test_money.py
- [X] T012 [P] Tests de propiedades Hypothesis de Money (asociatividad, ida y vuelta minor↔Decimal exacta) en backend/tests/property/test_money_properties.py
- [X] T013 [P] Tests unitarios de casos de uso de auth con fakes (registro, email duplicado case-insensitive, timezone IANA inválida rechazada y default `America/Bogota`, login, credenciales inválidas, logout, expiración deslizante) en backend/tests/unit/application/test_auth.py
- [X] T014 [P] Tests de integración API auth (register 201/409/422 con y sin `timezone`, login 200/401/429, logout 204, `/me` 401/200, cookie HttpOnly+SameSite=Lax, 403 sin `X-CSRF-Token`) en backend/tests/integration/api/test_auth_api.py
- [X] T015 [P] Tests de integración de plataforma (`/health` 200, formato RFC 9457, header `X-Request-ID`, 500 genérico sin detalles, `/currencies`, headers de seguridad `X-Content-Type-Options`/`Content-Security-Policy`/`Referrer-Policy`, CORS rechaza orígenes no listados) en backend/tests/integration/api/test_platform.py
- [X] T016 [P] Tests de componentes de auth (login/registro con validación, redirección de rutas protegidas sin sesión, manejo de 401 global) en frontend/tests/unit/auth.test.tsx

### Implementación

- [X] T017 [P] Implementar Currency (tabla ISO 4217 soportada) y Money inmutable según data-model.md › Value Objects › Currency.code, Currency.exponent, Money (incluye rango y política de redondeo) en backend/src/finanzas/domain/money.py
- [X] T018 [P] Definir errores de dominio tipados según data-model.md › Errores de dominio → HTTP en backend/src/finanzas/domain/errors.py
- [X] T019 [P] Definir puertos (Protocols de repositorios, `Clock`, `UnitOfWork`) en backend/src/finanzas/domain/ports.py
- [X] T020 [P] Implementar settings con pydantic-settings en backend/src/finanzas/config.py
- [X] T021 Implementar engine/sessionmaker síncrono, pragmas SQLite (WAL, `foreign_keys=ON`), UnitOfWork SQLAlchemy y generador UUID v7 en backend/src/finanzas/infrastructure/db.py
- [X] T022 Crear modelos ORM e índices de TODAS las entidades según data-model.md › User.email, User.password_hash, User.timezone, Session.user_id, Session.token_hash, Session.csrf_token, Session.expires_at, Account.user_id, Account.name, Account.type, Account.currency, Account.initial_balance_minor, Account.status, Category.user_id, Category.name, Category.kind, Transaction.user_id, Transaction.account_id, Transaction.kind, Transaction.amount_minor, Transaction.signed_amount_minor, Transaction.currency, Transaction.transaction_date, Transaction.description, Transaction.category_id, Transaction.transfer_id, Transaction.reverses_id, Transfer.user_id, Transfer.from_account_id, Transfer.to_account_id, Transfer.amount_minor, Transfer.transaction_date, Transfer.description (CHECKs para enums y montos > 0; índice único parcial de nombre activo con `sqlite_where`/`postgresql_where`) en backend/src/finanzas/infrastructure/models.py
- [X] T023 Inicializar Alembic (backend/alembic.ini, backend/migrations/env.py) y crear migración inicial con siembra de categorías del sistema de spec.md › FR-009 (Salario → income; Otros en ambos kinds; resto expense) en backend/migrations/versions/0001_initial.py
- [X] T024 Crear fixtures compartidas (SQLite en memoria, PostgreSQL con marker `postgres`, `TestClient`, fábrica de usuario autenticado con CSRF, `FakeClock`) en backend/tests/conftest.py
- [X] T025 [P] Implementar hash Argon2id, generación de token (256 bits) y SHA-256 en backend/src/finanzas/infrastructure/security.py
- [X] T026 Implementar entidades User/Session según data-model.md › User.email, User.timezone, Session.expires_at en backend/src/finanzas/domain/users.py y casos de uso register/login/logout/current_user en backend/src/finanzas/application/auth.py
- [X] T027 Implementar repositorios de User y Session en backend/src/finanzas/infrastructure/repositories.py
- [X] T028 Implementar logging structlog JSON con middleware `request_id` y redacción de campos sensibles (email, password, montos) en backend/src/finanzas/infrastructure/logging.py
- [X] T029 Implementar mapeo de errores de dominio y validación → `application/problem+json` en backend/src/finanzas/api/errors.py
- [X] T030 Implementar dependencias `get_uow`, `current_user` (401) y verificación CSRF double-submit (403) en backend/src/finanzas/api/deps.py
- [X] T031 Implementar schemas base (DecimalString/PositiveDecimalString, Money, Problem, Credentials, Registration, User) según contracts/openapi.yaml en backend/src/finanzas/api/schemas.py
- [X] T032 Implementar rutas `/auth/register`, `/auth/login` (rate limit 5/min por IP+email con limitador propio en backend/src/finanzas/api/rate_limit.py), `/auth/logout`, `/me` en backend/src/finanzas/api/routes/auth.py, `/currencies` en backend/src/finanzas/api/routes/currencies.py y `/health` en backend/src/finanzas/api/routes/health.py
- [X] T033 Implementar app factory con prefijo `/api/v1`, CORS restrictivo, headers de seguridad, middlewares y routers en backend/src/finanzas/main.py
- [X] T034 Crear test de contrato Schemathesis contra specs/001-account-transactions/contracts/openapi.yaml (parametrizado por endpoints implementados) en backend/tests/contract/test_openapi_contract.py
- [X] T035 [P] Script `gen:api` (openapi-typescript desde `/api/v1/openapi.json`) y wrapper openapi-fetch con `credentials: 'include'` + header `X-CSRF-Token` + parseo de Problem en frontend/src/api/client.ts
- [X] T036 [P] Tests primero y luego utilidades de formateo/parseo de montos string con `Intl.NumberFormat('es-CO')` sin usar float para cálculos en frontend/tests/unit/money.test.ts y frontend/src/lib/money.ts
- [X] T037 [P] Componentes UI compartidos (Button, Input, Select, FormField, MoneyText con negativo resaltado, ProblemAlert con errores por campo) en frontend/src/components/
- [X] T038 Feature auth (páginas login/registro con timezone detectada del navegador, contexto de sesión vía `/me`, rutas protegidas, layout con navegación) hasta pasar T016 en frontend/src/features/auth/ y frontend/src/routes.tsx

**Checkpoint**: usuario puede registrarse, iniciar sesión y ver un layout vacío; CI en verde

---

## Phase 3: User Story 1 - Crear cuentas (Priority: P1) 🎯 MVP

**Goal**: Crear, listar, editar, archivar y reactivar cuentas con moneda y saldo inicial

**Independent Test**: crear "Efectivo" COP con saldo inicial 50.000 y verla listada con saldo 50.000 (quickstart escenarios 1, 2)

### Tests for User Story 1 ⚠️

- [X] T039 [P] [US1] Tests unitarios de Account (validación de nombre, tipo, moneda, transiciones active⇄archived) en backend/tests/unit/domain/test_accounts.py
- [X] T040 [P] [US1] Tests unitarios de casos de uso (crear con saldo default 0, nombre duplicado case-insensitive → 409, cambio de moneda con transacciones → `CurrencyLockedError`, reactivar con nombre en conflicto → 409) en backend/tests/unit/application/test_accounts.py
- [X] T041 [P] [US1] Tests de integración API `/accounts` (CRUD, archive/unarchive, `status` filter, 404 para cuenta de otro usuario FR-015) en backend/tests/integration/api/test_accounts_api.py
- [X] T042 [P] [US1] Tests de componentes de lista y formulario de cuentas en frontend/tests/unit/accounts.test.tsx
- [X] T043 [P] [US1] Escribir E2E de quickstart escenarios 1 y 2 (en rojo hasta terminar la UI) en frontend/tests/e2e/accounts.spec.ts

### Implementation for User Story 1

- [X] T044 [P] [US1] Implementar entidad Account según data-model.md › Account.user_id, Account.name, Account.type, Account.currency, Account.initial_balance_minor, Account.status en backend/src/finanzas/domain/accounts.py
- [X] T045 [US1] Implementar AccountRepository (búsqueda de nombre activo case-insensitive, `has_transactions`, saldo = inicial + `SUM(signed_amount_minor)`); toda consulta filtra por el `user_id` del usuario actual (data-model.md › Account.user_id) y un recurso ajeno devuelve 404 en backend/src/finanzas/infrastructure/repositories.py
- [X] T046 [US1] Implementar casos de uso create/get/list/update/archive/unarchive en backend/src/finanzas/application/accounts.py
- [X] T047 [US1] Agregar schemas Account, AccountCreate, AccountUpdate en backend/src/finanzas/api/schemas.py
- [X] T048 [US1] Implementar rutas `/accounts`, `/accounts/{account_id}`, `/archive`, `/unarchive` en backend/src/finanzas/api/routes/accounts.py y registrarlas en backend/src/finanzas/main.py
- [X] T049 [US1] Implementar página de cuentas (lista con saldo, formulario crear/editar con select de moneda desde `/currencies`, archivar/reactivar) hasta pasar T042 y T043 en frontend/src/features/accounts/

**Checkpoint**: US1 funcional e independiente; T041–T043 en verde

---

## Phase 4: User Story 2 - Registrar ingresos y gastos (Priority: P1)

**Goal**: Registrar ingresos/gastos inmutables con categoría y anularlos vía reverso

**Independent Test**: cuenta con 100.000, gasto 30.000 + ingreso 10.000 → saldo 80.000; anular el gasto → 110.000 (quickstart escenarios 3–6, 11)

### Tests for User Story 2 ⚠️

- [ ] T050 [P] [US2] Tests unitarios de Transaction (signo por kind, reverso opuesto con misma fecha, reverso no anulable, descripción requerida sin categoría, categoría con kind distinto) en backend/tests/unit/domain/test_transactions.py
- [ ] T051 [P] [US2] Tests unitarios de casos de uso de categorías (listar sistema+propias, duplicado → 409) en backend/tests/unit/application/test_categories.py
- [ ] T052 [P] [US2] Tests unitarios de record/void (fecha futura según `User.timezone` con `FakeClock`, cuenta archivada, decimales de moneda, doble anulación → `AlreadyVoidedError`, anular pata de transferencia rechazado) en backend/tests/unit/application/test_transactions.py
- [ ] T053 [P] [US2] Tests de integración API `/transactions`, `/transactions/{id}`, `/void`, `/categories` (incl. 404 para recursos de otro usuario) en backend/tests/integration/api/test_transactions_api.py
- [ ] T054 [P] [US2] Test de concurrencia: dos registros simultáneos en la misma cuenta dejan saldo correcto (marker `postgres`) en backend/tests/integration/test_concurrency.py
- [ ] T055 [P] [US2] Tests de componentes de TransactionForm (monto string, categorías filtradas por kind, fecha default hoy, errores por campo, anular con confirmación) en frontend/tests/unit/transactions.test.tsx
- [ ] T056 [P] [US2] Escribir E2E de quickstart escenarios 3–6 y 11 (en rojo hasta terminar la UI) en frontend/tests/e2e/transactions.spec.ts

### Implementation for User Story 2

- [ ] T057 [P] [US2] Implementar Category según data-model.md › Category.user_id, Category.name, Category.kind en backend/src/finanzas/domain/categories.py
- [ ] T058 [P] [US2] Implementar Transaction y factoría de reverso según data-model.md › Transaction.user_id, Transaction.kind, Transaction.amount_minor, Transaction.signed_amount_minor, Transaction.currency, Transaction.transaction_date, Transaction.description, Transaction.category_id, Transaction.reverses_id (y Invariantes) en backend/src/finanzas/domain/transactions.py
- [ ] T059 [US2] Implementar CategoryRepository y TransactionRepository append-only (sin métodos update/delete; `is_voided`/`voided_by_id` derivados); toda consulta de transacciones filtra por el `user_id` del usuario actual (data-model.md › Transaction.user_id); las categorías visibles son `user_id = actual OR user_id IS NULL` (sistema) y solo las propias se crean con el `user_id` actual (data-model.md › Category.user_id); un recurso ajeno devuelve 404 en backend/src/finanzas/infrastructure/repositories.py
- [ ] T060 [US2] Implementar casos de uso de categorías en backend/src/finanzas/application/categories.py
- [ ] T061 [US2] Implementar casos de uso record_transaction y void_transaction (cuenta activa, moneda de la cuenta, fecha default hoy en tz del usuario) en backend/src/finanzas/application/transactions.py
- [ ] T062 [US2] Agregar schemas TransactionCreate, Transaction, Category en backend/src/finanzas/api/schemas.py
- [ ] T063 [US2] Implementar rutas en backend/src/finanzas/api/routes/transactions.py y backend/src/finanzas/api/routes/categories.py; registrarlas en backend/src/finanzas/main.py
- [ ] T064 [US2] Implementar formulario de transacción (kind, monto string, fecha default hoy, categoría filtrada por kind, crear categoría inline) y acción anular con confirmación; invalidar queries de cuentas; hasta pasar T055 y T056 en frontend/src/features/transactions/

**Checkpoint**: US1 + US2 = MVP completo; T053–T056 en verde

---

## Phase 5: User Story 3 - Ver saldos e historial por cuenta (Priority: P2)

**Goal**: Resumen con saldos y totales por moneda, historial con saldo corrido y filtros, saldo a fecha

**Independent Test**: 3 cuentas con movimientos; cada saldo = inicial + ingresos − gastos; historial filtrado por mes correcto (quickstart escenarios 7, 8)

### Tests for User Story 3 ⚠️

- [ ] T065 [P] [US3] Tests unitarios de balances (saldo a fecha inclusivo, saldo corrido, saldo de cierre de período, totales agrupados por moneda, cuentas archivadas excluidas del resumen) en backend/tests/unit/application/test_balances.py
- [ ] T066 [P] [US3] Test de propiedades SC-002: ≥10.000 transacciones aleatorias con reversos; saldo del sistema == suma manual exacta (marker `property`) en backend/tests/property/test_balance_properties.py
- [ ] T067 [P] [US3] Tests de integración API `/summary`, `/accounts/{id}/balance`, `/accounts/{id}/transactions` (orden por `transaction_date` no por registro, filtros `from`/`to`, paginación por cursor estable, `limit` máx. 200, datos de otro usuario nunca incluidos) en backend/tests/integration/api/test_balances_api.py
- [ ] T068 [P] [US3] Test de rendimiento SC-003: 5.000 transacciones, resumen e historial < 1 s (marker `perf`) en backend/tests/perf/test_balances_perf.py
- [ ] T069 [P] [US3] Tests de componentes Summary y AccountHistory (totales por moneda, negativos resaltados, filtro de fechas, carga por cursor, anuladas/reversos diferenciados, selector "saldo al día") en frontend/tests/unit/summary.test.tsx y frontend/tests/unit/history.test.tsx
- [ ] T070 [P] [US3] Escribir E2E de quickstart escenarios 7 y 8 (en rojo hasta terminar la UI) en frontend/tests/e2e/balances.spec.ts

### Implementation for User Story 3

- [ ] T071 [US3] Implementar consultas: ledger con `SUM() OVER` por `(transaction_date, recorded_at, id)`, keyset cursor base64, saldo a fecha y totales por moneda, todas filtradas por `user_id` (data-model.md › Account.user_id, Transaction.user_id) en backend/src/finanzas/infrastructure/repositories.py
- [ ] T072 [US3] Implementar casos de uso get_summary, get_balance_as_of, get_ledger en backend/src/finanzas/application/balances.py
- [ ] T073 [US3] Agregar schemas Summary, LedgerEntry, BalanceResponse en backend/src/finanzas/api/schemas.py
- [ ] T074 [US3] Implementar `/summary` en backend/src/finanzas/api/routes/summary.py y `/accounts/{id}/balance`, `/accounts/{id}/transactions` en backend/src/finanzas/api/routes/accounts.py
- [ ] T075 [P] [US3] Implementar página resumen (tarjeta por cuenta, saldo negativo resaltado, totales por moneda) como página de inicio en frontend/src/features/summary/
- [ ] T076 [P] [US3] Implementar historial de cuenta (filtro de fechas, scroll infinito por cursor, saldo corrido, anuladas/reversos diferenciados, saldo de cierre, selector "saldo al día X" vía `/accounts/{id}/balance`) en frontend/src/features/transactions/AccountHistory.tsx

**Checkpoint**: US1–US3 funcionales; T067, T069, T070 en verde

---

## Phase 6: User Story 4 - Transferencias entre cuentas (Priority: P3)

**Goal**: Transferir entre cuentas propias de la misma moneda de forma atómica y anularlas

**Independent Test**: "Banco" 1.000.000 → "Efectivo" 0, transferir 200.000 → 800.000 / 200.000 (quickstart escenarios 9, 10)

### Tests for User Story 4 ⚠️

- [ ] T077 [P] [US4] Tests unitarios de transferencias (misma cuenta, monedas distintas, cuenta archivada, anular revierte ambas patas, doble anulación) en backend/tests/unit/application/test_transfers.py
- [ ] T078 [P] [US4] Tests de integración API `/transfers` y `/transfers/{id}/void` (atomicidad: fallo en segunda pata no persiste nada; aparece en ambos historiales; totales por moneda sin cambio; cuenta de otro usuario → 404) en backend/tests/integration/api/test_transfers_api.py
- [ ] T079 [P] [US4] Tests de componentes de TransferForm (destino filtrado por misma moneda, misma cuenta no seleccionable, anulación con confirmación) en frontend/tests/unit/transfers.test.tsx
- [ ] T080 [P] [US4] Escribir E2E de quickstart escenarios 9 y 10 (en rojo hasta terminar la UI) en frontend/tests/e2e/transfers.spec.ts

### Implementation for User Story 4

- [ ] T081 [US4] Implementar Transfer y generación de patas según data-model.md › Transfer.user_id, Transfer.from_account_id, Transfer.to_account_id, Transfer.amount_minor, Transfer.transaction_date, Transfer.description, Transaction.transfer_id en backend/src/finanzas/domain/transactions.py
- [ ] T082 [US4] Implementar TransferRepository; toda consulta filtra por el `user_id` del usuario actual (data-model.md › Transfer.user_id) y un recurso ajeno devuelve 404 en backend/src/finanzas/infrastructure/repositories.py
- [ ] T083 [US4] Implementar casos de uso create_transfer y void_transfer en una sola unidad de trabajo en backend/src/finanzas/application/transfers.py
- [ ] T084 [US4] Agregar schemas TransferCreate, Transfer en backend/src/finanzas/api/schemas.py y rutas en backend/src/finanzas/api/routes/transfers.py; registrarlas en backend/src/finanzas/main.py
- [ ] T085 [US4] Implementar formulario de transferencia y anulación hasta pasar T079 y T080 en frontend/src/features/transfers/

**Checkpoint**: todas las historias funcionales; T078–T080 en verde

---

## Phase 7: Polish & Cross-Cutting Concerns

- [ ] T086 [P] Test de redacción de logs: ninguna línea contiene email, password ni montos tras flujos completos en backend/tests/integration/test_log_redaction.py
- [ ] T087 [P] Test E2E de aislamiento entre usuarios (quickstart escenario 12) en frontend/tests/e2e/isolation.spec.ts
- [ ] T088 [P] Script de backup y restauración de la base (SQLite `.backup` / `pg_dump`) con test de restauración en backend/scripts/backup.sh y backend/tests/integration/test_backup_restore.py
- [ ] T089 [P] Registrar ADRs en docs/adr/: 0001-money-representation (incluye política de redondeo de data-model.md › Money), 0002-derived-balances, 0003-session-auth
- [ ] T090 [P] Crear CHANGELOG.md con entrada de la versión 0.1.0
- [ ] T091 Revisión de accesibilidad y diseño responsive móvil de todas las páginas en frontend/src/
- [ ] T092 Ejecutar validación completa de specs/001-account-transactions/quickstart.md (quality gates + 12 escenarios + SC-002/SC-003) y corregir hallazgos

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (1)** → **Foundational (2)** → historias (3–6) → **Polish (7)**
- T001 bloquea T002–T003; T022 bloquea T023; T021–T024 bloquean todos los tests de integración
- T016 antes de T038 (test-first del frontend)

### User Story Dependencies

- **US1 (P1)**: solo Foundational
- **US2 (P1)**: Foundational; usa cuentas existentes (sus tests las siembran por repositorio sin depender de la UI de US1)
- **US3 (P2)**: Foundational; sus tests siembran cuentas y transacciones directamente
- **US4 (P3)**: Foundational; reutiliza `Transaction` de US2 (T058) para las patas

### Within Each User Story

- Tests (unitarios, integración, componentes, E2E) escritos y en rojo → dominio → repositorio → casos de uso → schemas → rutas → UI hasta poner en verde componentes y E2E
- Tareas que editan `repositories.py`, `schemas.py`, `routes/accounts.py`, `domain/transactions.py` o `main.py` son secuenciales entre sí

### Parallel Opportunities

- Setup: T003–T010 en paralelo tras T001–T002
- Foundational: tests T011–T016 juntos; T017–T020 y T025 juntos; frontend T035–T037 en paralelo con todo el backend
- Cada historia: todos sus tests [P] juntos; entidades de dominio [P] juntas
- US3 y US4 en paralelo tras US2 si hay capacidad

---

## Parallel Example: User Story 2

```bash
# Tests en paralelo (deben fallar):
Task: "Tests unitarios de Transaction en backend/tests/unit/domain/test_transactions.py"
Task: "Tests unitarios de categorías en backend/tests/unit/application/test_categories.py"
Task: "Tests unitarios record/void en backend/tests/unit/application/test_transactions.py"
Task: "Tests API en backend/tests/integration/api/test_transactions_api.py"
Task: "Tests de TransactionForm en frontend/tests/unit/transactions.test.tsx"
Task: "E2E escenarios 3–6 y 11 en frontend/tests/e2e/transactions.spec.ts"

# Dominio en paralelo:
Task: "Category en backend/src/finanzas/domain/categories.py"
Task: "Transaction en backend/src/finanzas/domain/transactions.py"
```

---

## Implementation Strategy

### MVP First (US1 + US2)

1. Phase 1 Setup → Phase 2 Foundational
2. US1 (cuentas) → validar escenarios 1–2
3. US2 (ingresos/gastos) → validar escenarios 3–6 y 11
4. **STOP and VALIDATE**: ya es usable para registrar finanzas personales

### Incremental Delivery

1. + US3 → resumen e historial (escenarios 7, 8)
2. + US4 → transferencias (escenarios 9, 10)
3. Polish → validación completa del quickstart

---

## Notes

- Commit por tarea o grupo lógico con Conventional Commits
- Verificar que cada test falla antes de implementar (Red → Green → Refactor)
- `[P]` = archivos distintos sin dependencias pendientes
