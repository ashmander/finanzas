<!--
Sync Impact Report (1.0.0 → 1.1.0, MINOR)
- IV. Contrato de API Primero: excepción a "cambio incompatible → nueva versión" cuando todos
  los consumidores se despliegan en el mismo artefacto que el backend (motivo: feature 004,
  campo obligatorio `accepted_policy_version` en el registro; único cliente = SPA en la misma
  imagen). Sin migración: ninguna feature previa queda en incumplimiento.
- Plantillas: sin cambios necesarios.
-->
# Finanzas Constitution

## Core Principles

### I. Integridad Financiera (NO NEGOCIABLE)

- Los montos MUST representarse con `Decimal` (backend) o enteros en unidades menores
  (centavos); el uso de `float`/`number` de punto flotante para dinero está PROHIBIDO.
- Todo monto MUST ir acompañado de su moneda (código ISO 4217). Operar montos de
  monedas distintas sin conversión explícita MUST fallar.
- El redondeo MUST ser explícito, centralizado y documentado (por defecto `ROUND_HALF_EVEN`).
- Las transacciones registradas MUST ser inmutables: correcciones se hacen con
  ajustes/reversos o con historial auditable, nunca con borrado silencioso.
- Fechas/horas MUST almacenarse en UTC con zona horaria; la conversión a hora local
  ocurre solo en presentación.
- Saldos derivados MUST ser reproducibles a partir de las transacciones.

**Rationale**: un error de precisión o una edición sin rastro invalida la confianza en
todos los reportes; la exactitud del dinero es el requisito central del producto.

### II. Test-First (NO NEGOCIABLE)

- Ciclo Red-Green-Refactor obligatorio: el test se escribe y falla antes de implementar.
- Cobertura mínima: 90% en la capa de dominio, 80% global (backend y frontend).
- Tipos requeridos: unitarios (dominio), integración (repositorios + DB real en
  contenedor o SQLite en memoria), contrato (API vs. OpenAPI) y E2E para flujos críticos
  (registrar transacción, ver saldo, reportes).
- Todo bug corregido MUST incluir un test de regresión que lo reproduzca.
- Tests MUST ser deterministas: sin dependencia de reloj, red ni orden de ejecución.

**Rationale**: los tests son la especificación ejecutable y protegen los cálculos
financieros ante cambios futuros.

### III. Arquitectura por Capas y Dominio Aislado

- Backend organizado en capas: `domain` → `application` (casos de uso) →
  `infrastructure` (DB, APIs externas) → `api` (FastAPI).
- La capa `domain` MUST NOT importar frameworks (FastAPI, SQLAlchemy, Pydantic de API).
- Dependencias apuntan hacia el dominio; la infraestructura se inyecta vía interfaces.
- Frontend separa UI (componentes), estado de servidor (TanStack Query) y acceso a API
  (cliente generado); la lógica de negocio NO vive en componentes.

**Rationale**: aislar reglas financieras permite testearlas rápido y cambiar de DB o
framework sin reescribirlas.

### IV. Contrato de API Primero

- El esquema OpenAPI es la fuente de verdad entre backend y frontend.
- El cliente TypeScript del frontend MUST generarse desde OpenAPI; tipos duplicados a mano
  están prohibidos.
- La API MUST estar versionada (`/api/v1`); cambios incompatibles requieren nueva versión,
  salvo cuando todos los consumidores de la API se despliegan en el mismo artefacto que el
  backend (hoy: el frontend del monorepo, servido desde la misma imagen). En ese caso el cambio
  MUST documentarse en el contrato de la feature y en `CHANGELOG.md`, y el cliente MUST
  regenerarse en el mismo PR. La excepción deja de aplicar en cuanto exista un consumidor
  desplegado por separado (app móvil, integraciones, API pública).
- Errores MUST seguir un formato uniforme (RFC 9457 Problem Details).
- Validación de entrada MUST ocurrir en el borde (Pydantic) y reglas de negocio en dominio.

**Rationale**: un contrato explícito evita desincronización y errores silenciosos entre capas.

### V. Seguridad y Privacidad por Defecto

- Secretos y credenciales MUST cargarse desde variables de entorno; nunca en el repositorio
  (`.env` ignorado por git, `.env.example` versionado).
- Datos financieros y personales MUST NOT aparecer en logs, mensajes de error ni URLs.
- Todo endpoint MUST requerir autenticación salvo los explícitamente públicos (health).
- Se aplican controles OWASP Top 10: consultas parametrizadas (ORM), CORS restrictivo,
  headers de seguridad, rate limiting en autenticación.
- Dependencias MUST escanearse por vulnerabilidades en CI (`pip-audit`, `npm audit`).
- Backups de la base de datos MUST existir y su restauración MUST probarse.

**Rationale**: la aplicación maneja información financiera sensible; la seguridad no es
una feature opcional.

### VI. Tipado Estricto y Calidad de Código

- Python: type hints obligatorios, `mypy --strict` sin errores, `ruff` (lint + format).
- TypeScript: `strict: true`, prohibido `any` sin justificación comentada; ESLint + Prettier.
- Funciones pequeñas con una responsabilidad; nombres descriptivos en inglés en el código.
- Sin código muerto, sin comentarios que repitan el código; los comentarios explican el *por qué*.
- Pre-commit hooks MUST ejecutar formato, lint y type-check.

**Rationale**: el tipado estricto detecta errores antes de ejecutar y hace el código
autodocumentado.

### VII. Observabilidad y Manejo de Errores

- Logging estructurado (JSON) con niveles adecuados e ID de correlación por request.
- Errores esperados se modelan explícitamente (excepciones de dominio tipadas); errores
  inesperados se registran con contexto y se devuelven como 500 genérico sin filtrar detalles.
- Endpoint de health check obligatorio.
- Prohibido capturar excepciones y silenciarlas (`except: pass`).

**Rationale**: sin visibilidad no se pueden diagnosticar discrepancias en saldos o fallos.

### VIII. Simplicidad (YAGNI)

- Se construye solo lo que pide una spec aprobada; nada "por si acaso".
- Monolito modular (un backend, un frontend); microservicios prohibidos sin justificación.
- Preferir la librería estándar y dependencias maduras; cada dependencia nueva MUST
  justificarse en el plan.
- Toda complejidad añadida MUST documentarse en la sección *Complexity Tracking* del plan.

**Rationale**: un proyecto personal sostenible depende de mantener baja la carga de
mantenimiento.

## Restricciones Técnicas

- **Backend**: Python 3.13, FastAPI, SQLAlchemy 2.x / SQLModel, Alembic, Pydantic v2,
  gestionado con `uv`.
- **Frontend**: React + TypeScript + Vite, TanStack Query, cliente generado desde OpenAPI.
- **Base de datos**: SQLite en desarrollo inicial; PostgreSQL cuando haya despliegue o
  multiusuario. Todo cambio de esquema MUST ir en una migración Alembic versionada y reversible.
- **Testing**: pytest (+ pytest-cov, hypothesis para propiedades de cálculos monetarios),
  Vitest + Testing Library, Playwright para E2E.
- **Configuración**: 12-factor; una sola fuente de configuración por entorno.
- **Internacionalización**: formato de moneda/fecha según locale en la UI; el dominio es
  agnóstico de locale.

## Flujo de Desarrollo y Quality Gates

- Flujo Spec-Driven: `/speckit-specify` → `/speckit-clarify` (si hay ambigüedad) →
  `/speckit-plan` → `/speckit-tasks` → `/speckit-analyze` → `/speckit-implement`.
- Cada feature en su propia rama; trabajo integrado vía Pull Request, nunca push directo a `main`.
- Commits siguen Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`).
- CI MUST pasar antes de merge: formato, lint, type-check, tests, cobertura mínima,
  auditoría de dependencias y build del frontend.
- Cada PR MUST verificar cumplimiento con esta constitución (checklist en la descripción).
- Cambios visibles para el usuario se documentan en `CHANGELOG.md`; versionado SemVer.
- Decisiones arquitectónicas relevantes se registran como ADR en `docs/adr/`.

## Governance

- Esta constitución prevalece sobre cualquier otra práctica o guía del proyecto.
- Enmiendas: se proponen vía PR que modifique este archivo, con justificación, impacto y
  plan de migración si aplica; se aprueban al hacer merge.
- Versionado de la constitución (SemVer):
  - MAJOR: eliminación o redefinición incompatible de principios.
  - MINOR: nuevo principio/sección o ampliación material de guía.
  - PATCH: aclaraciones y correcciones de redacción.
- Cumplimiento: cada plan (`/speckit-plan`) MUST pasar el *Constitution Check*; las
  violaciones solo se aceptan justificadas en *Complexity Tracking*.
- Revisión periódica de la constitución al menos cada 6 meses o al cambiar el stack.

**Version**: 1.1.0 | **Ratified**: 2026-11-24 | **Last Amended**: 2026-12-07
