# Research: Registro de Transacciones y Saldos por Cuenta

Cada decisión resuelve una incógnita del Technical Context de [plan.md](./plan.md).

## R1. Representación del dinero

- **Decision**: en DB, monto como entero `BIGINT` en unidades menores + `currency` (ISO 4217,
  `CHAR(3)`). En dominio, value object `Money(amount: Decimal, currency: Currency)` inmutable.
  En la API, monto como **string decimal** (`"25500.00"`) + `currency`. Exponente por moneda
  desde tabla ISO 4217 embebida (COP=2, USD=2, JPY=0).
- **Rationale**: enteros son exactos y portables (SQLite no tiene DECIMAL real); strings evitan
  la pérdida de precisión de `number` en JSON/JS. Cumple Principio I.
- **Alternatives**: `NUMERIC(19,4)` (no exacto en SQLite); float (prohibido); `number` en JSON
  (pierde precisión > 2^53 y con decimales).

## R2. Cálculo de saldos

- **Decision**: no se almacena saldo. `saldo = initial_balance + SUM(signed_amount)` vía query
  agregada; saldo corrido del historial con `SUM() OVER (ORDER BY date, recorded_at, id)`.
  Cada transacción guarda `signed_amount` (positivo entra, negativo sale).
- **Rationale**: saldo siempre reproducible (Principio I, FR-011), sin condiciones de carrera en
  registros concurrentes; 5.000 filas por cuenta se agregan en ms con índice
  `(account_id, transaction_date)`.
- **Alternatives**: saldo cacheado en `accounts` (riesgo de desincronización, requiere locks);
  snapshots periódicos (YAGNI para el volumen esperado; se reevalúa si SC-003 falla).

## R3. Inmutabilidad y anulación

- **Decision**: tabla `transactions` append-only. Anular crea fila `kind=reversal` con
  `signed_amount` opuesto y `reverses_id` → original; `UNIQUE(reverses_id)` impide doble
  anulación. Estado "anulada" se deriva de la existencia del reverso. Sin `UPDATE`/`DELETE`
  desde la capa de aplicación.
- **Rationale**: auditable y simple; FR-008, SC-005.
- **Alternatives**: soft delete con flag (pierde rastro del momento de corrección); event
  sourcing completo (sobredimensionado).

## R4. Transferencias

- **Decision**: entidad `Transfer` con dos patas en `transactions` (`transfer_out` /
  `transfer_in`) creadas en una sola transacción de DB. Anular la transferencia revierte ambas
  patas atómicamente. Validación: cuentas distintas, misma moneda, ambas activas.
- **Rationale**: cada cuenta ve su movimiento en su historial; atomicidad garantizada por la DB.
- **Alternatives**: una fila con origen y destino (complica el historial y el saldo corrido).

## R5. Autenticación y sesión

- **Decision**: email + contraseña, hash Argon2id (`argon2-cffi`). Sesión server-side: tabla
  `sessions` con token aleatorio (256 bits, se guarda su hash SHA-256), cookie `HttpOnly`,
  `Secure`, `SameSite=Lax`, expiración 14 días deslizante. Protección CSRF con double-submit
  token (header `X-CSRF-Token`) en métodos mutantes. Rate limiting en login (5/min por IP+email).
- **Rationale**: sesiones revocables, sin tokens en `localStorage` (mitiga XSS); Principio V.
- **Alternatives**: JWT (no revocable sin lista negra, más complejo); OAuth/SSO (dependencia
  externa innecesaria para uso personal; se puede agregar luego).

## R6. Fechas y zona horaria

- **Decision**: `transaction_date` es `DATE` (día calendario del usuario). `recorded_at` es
  timestamp UTC con zona. Usuario tiene `timezone` (IANA, default `America/Bogota`); "fecha
  futura" se valida contra la fecha actual en esa zona.
- **Rationale**: FR-007 y orden por fecha de transacción (US3-AS3); Principio I (UTC).

## R7. Capa de persistencia

- **Decision**: SQLAlchemy 2.x (ORM, estilo tipado `Mapped[]`) **síncrono** + Alembic. Modelos
  ORM viven en `infrastructure/`, mapeados a entidades de dominio puras (dataclasses).
  SQLite (WAL, `foreign_keys=ON`) en dev; tests de integración corren también contra
  PostgreSQL vía Testcontainers en CI.
- **Rationale**: SQLModel mezcla modelo de API y de DB, violando Principio III. Sync es más
  simple y suficiente (FastAPI ejecuta endpoints sync en threadpool); YAGNI.
- **Alternatives**: SQLModel; SQLAlchemy async (complejidad sin beneficio a esta escala).

## R8. Contrato y cliente frontend

- **Decision**: FastAPI genera OpenAPI; `contracts/openapi.yaml` es el contrato de diseño y un
  test de contrato (Schemathesis) valida la implementación. Frontend genera tipos con
  `openapi-typescript` y usa `openapi-fetch`. Errores RFC 9457 (`application/problem+json`).
- **Rationale**: Principio IV, sin tipos duplicados a mano.

## R9. Paginación del historial

- **Decision**: keyset pagination ordenada por `(transaction_date DESC, recorded_at DESC, id DESC)`
  con cursor opaco (base64); `limit` por defecto 50, máx. 200.
- **Rationale**: estable ante inserciones y eficiente; offset degrada con volumen.

## R10. Frontend

- **Decision**: React 19 + TypeScript strict + Vite; React Router; TanStack Query; React Hook
  Form + Zod para formularios; Tailwind CSS; formato con `Intl.NumberFormat`/`Intl.DateTimeFormat`
  (locale `es-CO`). Montos se manejan como string en el cliente; conversión solo para mostrar.
- **Rationale**: stack establecido en la constitución, dependencias maduras.
- **Alternatives**: Next.js (SSR innecesario, segundo runtime de servidor).

## R11. Observabilidad y calidad

- **Decision**: `structlog` (JSON) con middleware de `request_id`; `/api/v1/health`. Calidad:
  `ruff`, `mypy --strict`, `pytest-cov`, `hypothesis` (propiedades de `Money` y saldos),
  `pip-audit`; frontend `eslint`, `prettier`, `vitest`, Playwright E2E; `pre-commit`.
- **Rationale**: Principios VI y VII.

## R12. Categorías iniciales

- **Decision**: categorías del sistema (sin dueño) sembradas por migración, con `kind`
  (`income`/`expense`); el usuario crea propias. La categoría de una transacción MUST coincidir
  con su tipo.
- **Rationale**: FR-009; evita duplicar la siembra por usuario.
