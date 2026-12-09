---

description: "Task list for feature 004-production-deploy"
---

# Tasks: Despliegue a producción del MVP para usuarios invitados

**Input**: Design documents from `/specs/004-production-deploy/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/openapi.yaml, quickstart.md

**Tests**: INCLUIDOS y obligatorios para el código de la app. La constitución (Principio II,
Test-First) exige escribir cada test y verlo fallar antes de implementar. Lo que vive en la nube
(Terraform, Cloud Run, Neon, Arize AX) no se prueba en CI: CI corre `terraform fmt`/`validate`
y el resto se valida a mano con los escenarios V1–V14 de [quickstart.md](./quickstart.md).

**Organization**: tareas agrupadas por historia de usuario; cada historia se puede probar por
separado.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1 app disponible y segura en la nube, US2 registro solo por invitación,
  US3 configuración insegura no arranca, US4 autorización y política (Ley 1581),
  US5 derechos del titular y soporte, US6 operación y costo, US7 IP real en el límite de login
- Paths: `backend/src/finanzas/`, `backend/tests/`, `frontend/src/`, `frontend/tests/`,
  `infra/`, raíz del repo
- Citas `data-model.md › Entity.field` remiten a la restricción canónica; no se duplican aquí.
- Tareas **[manual]**: las hace el dueño en consolas o con `gcloud`/`terraform` (no las ejecuta
  un agente: crean recursos con costo o manejan secretos).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: esqueleto de `infra/`, verificación de supuestos de proveedores y CI.

- [X] T001 Verificar y anotar en research.md (sección nueva "Verificación 2026-12") con fecha y fuente: precios y free tier vigentes de Cloud Run, Secret Manager, Artifact Registry, Cloud Scheduler, Cloud Logging y Neon; retención y límites del free tier de Phoenix Cloud y su header de autenticación OTLP (research.md › R17, R18); soporte de domain mappings en `us-east1` (R4); que EE.UU. sigue en la lista de países adecuados de la SIC (R19). Si algo invalida una decisión, actualizar research.md y plan.md antes de seguir
- [X] T002 [P] Crear esqueleto Terraform en infra/terraform/: `versions.tf` (terraform ≥ 1.9, `hashicorp/google` con versión fija), `providers.tf`, `backend.tf` (GCS, bucket y prefijo por `-backend-config`), `variables.tf` (project_id, region=`us-east1`, owner_email, public_origin, data_controller_name, data_controller_contact) y `terraform.tfvars.example`; agregar `*.tfvars`, `.terraform/` y `*.tfstate*` a .gitignore (research.md › R1)
- [X] T003 [P] Crear infra/terraform/apis.tf con `google_project_service` para run, artifactregistry, secretmanager, cloudbuild, cloudscheduler, monitoring, logging, billingbudgets, iam (research.md › R1)
- [X] T004 [P] Agregar job `infra` a .github/workflows/ci.yml (`hashicorp/setup-terraform`, `terraform fmt -check -recursive` y `terraform init -backend=false && terraform validate` en infra/terraform) y hook `terraform_fmt` en .pre-commit-config.yaml (plan.md › Constitution Check VI)
- [X] T005 [P] Crear infra/README.md con secciones vacías a completar en cada historia: Bootstrap, Secretos (incluye rotación: agregar versión → desplegar → verificar → `gcloud secrets versions destroy` de la anterior; research.md › R8), Deploy y rollback, Carga inicial, Procedimientos del titular, Copias y restauración, Diagnóstico, Costos, DPA de proveedores

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: nuevas variables de configuración (sin validación aún) y separación migración/arranque, que todas las historias usan.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T006 Test en backend/tests/unit/test_settings.py (crear o ampliar): defaults de las variables nuevas de data-model.md › Settings (`invited_emails` vacío, `trusted_proxy_hops`=0, `static_dir` None, `data_controller_name`/`_contact` de desarrollo, `otel_headers` None) y que `invited_emails` se normaliza con `normalize_email` y se deduplica (data-model.md › Invitación). Ver fallar
- [X] T007 Agregar a backend/src/finanzas/config.py las variables de data-model.md › Settings (FINANZAS_INVITED_EMAILS, FINANZAS_TRUSTED_PROXY_HOPS, FINANZAS_STATIC_DIR, FINANZAS_DATA_CONTROLLER_NAME, FINANZAS_DATA_CONTROLLER_CONTACT, FINANZAS_OTEL_HEADERS), con la normalización de data-model.md › Invitación (`invited_emails: frozenset[str]`; `otel_headers: SecretStr | None`) y a backend/.env.example con comentarios; T006 en verde
- [X] T008 Quitar `alembic upgrade head` del `CMD` de backend/Dockerfile (solo sirve) y moverlo a `command:` del servicio `backend` en docker-compose.yml (`sh -c "alembic upgrade head && fastapi run …"`); verificar quickstart L4 (research.md › R6)

**Checkpoint**: configuración extendida, flujo local intacto.

---

## Phase 3: User Story 1 - App disponible por dirección segura (Priority: P1) 🎯 MVP

**Goal**: la app corre en Cloud Run con Neon, sirve SPA + API desde el mismo origen por HTTPS, migra antes de publicar y se despliega con un script.

**Independent Test**: quickstart L3, V1, V2, V3, V4 y V8 (solo el dueño).

### Tests for User Story 1 ⚠️

- [X] T009 [P] [US1] Tests en backend/tests/integration/api/test_spa_and_headers.py: con `static_dir` apuntando a un dist de prueba (tmp_path con `index.html` y `assets/app-abc123.js`): `/` y `/accounts/x` (recarga directa) devuelven `index.html` con `Cache-Control: no-cache`; `/assets/app-abc123.js` con `public, max-age=31536000, immutable`; `/api/v1/no-existe` sigue siendo 404 Problem JSON (no index); sin `static_dir` no se sirve nada fuera de `/api`. Encabezados: rutas `/api/*` mantienen la CSP actual; rutas SPA llevan la CSP y `Permissions-Policy` de research.md › R14; `Strict-Transport-Security` solo con `env=production`. Ver fallar
- [X] T010 [P] [US1] Test en backend/tests/unit/infrastructure/test_db.py: `create_db_engine` con URL Postgres configura `pool_pre_ping` y `pool_recycle=300` (research.md › R5). Ver fallar

### Implementation for User Story 1

- [X] T011 [US1] Crear backend/src/finanzas/api/static.py: montaje de `StaticFiles` para `assets/` con caché inmutable y fallback a `index.html` (`no-cache`) para GET que no empiezan por `/api`; registrarlo en `create_app` de backend/src/finanzas/main.py solo si `settings.static_dir` está definido, después de los routers (research.md › R3)
- [X] T012 [US1] En backend/src/finanzas/main.py separar `security_headers_middleware` por tipo de ruta (API vs SPA) y agregar HSTS en producción (research.md › R14); T009 en verde
- [X] T013 [P] [US1] Agregar `pool_recycle=300` en backend/src/finanzas/infrastructure/db.py para Postgres; T010 en verde
- [X] T014 [US1] Crear Dockerfile en la raíz: etapa `node:22-slim` + pnpm que ejecuta `pnpm build` de frontend/; etapa `python:3.13-slim` con uv (como backend/Dockerfile), `postgresql-client-17` desde el repo PGDG, copia `frontend/dist` a `/app/static`, `ENV FINANZAS_STATIC_DIR=/app/static`, usuario no root, `CMD fastapi run … --host 0.0.0.0 --port ${PORT:-8080}`; agregar .dockerignore en la raíz (excluye node_modules, .venv, *.db, .env*, tests de e2e). Verificar quickstart L3 y que el build de Vite no requiera `'unsafe-inline'` (research.md › R3, R14, R15)
- [X] T015 [US1] Agregar a .github/workflows/ci.yml un paso que construya el Dockerfile de la raíz (sin push) para detectar roturas de la imagen de producción
- [X] T016 [P] [US1] Crear en infra/terraform/iam.tf la cuenta de servicio `finanzas-app` (runtime del servicio y de los jobs) con `roles/secretmanager.secretAccessor` sobre cada secreto de T019 y `roles/logging.logWriter` (research.md › R8)
- [X] T017 [P] [US1] Agregar en infra/terraform/iam.tf la cuenta de servicio `finanzas-scheduler` con `roles/run.invoker` solo sobre el job `finanzas-backup`; la usa el scheduler de T063 (research.md › R15)
- [X] T018 [P] [US1] Crear infra/terraform/registry.tf: Artifact Registry `finanzas` (docker, `us-east1`) con política de limpieza que conserva las 10 versiones más recientes (research.md › R18)
- [X] T019 [P] [US1] Crear infra/terraform/secrets.tf: `google_secret_manager_secret` (sin versiones) para `FINANZAS_DATABASE_URL`, `FINANZAS_OPENAI_API_KEY`, `FINANZAS_VOICE_NOTE_SECRET`, `FINANZAS_INVITED_EMAILS`, `FINANZAS_OTEL_HEADERS`, replicación automática (research.md › R2, R8)
- [X] T020 [US1] Crear infra/terraform/run.tf: servicio `finanzas` (min 0, max 1, concurrency 40, 1 vCPU/512 MiB, startup CPU boost, sonda de arranque `/api/v1/health`, ingress all, invocación pública `allUsers` run.invoker, env no secretos de research.md › R8 y secretos por referencia `latest`, `lifecycle.ignore_changes` de image y anotaciones de cliente) y jobs `finanzas-migrate` (`alembic upgrade head`) y `finanzas-ops` (args vacíos), misma cuenta de servicio; el env no secreto y las referencias a secretos se definen **una sola vez** en un bloque `locals` y los usan el servicio y todos los jobs (incluido `finanzas-backup` de T063), porque `migrations/env.py` construye `Settings()` y en producción valida todo (research.md › R3, R6 › Configuración de los jobs, R13); outputs.tf con URL del servicio
- [X] T021 [US1] Crear infra/deploy.sh (bash, `set -euo pipefail`): exige árbol limpio en `main`, etiqueta = `git rev-parse --short HEAD`; `gcloud builds submit` con el Dockerfile de la raíz → Artifact Registry; `gcloud run jobs update finanzas-migrate --image` + `gcloud run jobs execute --wait` (si falla: exit ≠ 0 sin desplegar); actualizar imagen de `finanzas-ops`; `gcloud run deploy finanzas --image`; imprime URL y cómo hacer rollback (`gcloud run services update-traffic --to-revisions`) (research.md › R6, R7)
- [X] T022 [US1] Completar infra/README.md › Bootstrap, Secretos, Deploy y rollback y Carga inicial: crear proyecto y bucket de estado con versionado; `terraform init -backend-config` y `apply`; crear Neon (Postgres 17, `aws-us-east-1`, URL pooled con `sslmode=require`) y Phoenix Cloud a mano; cargar valores con `gcloud secrets versions add --data-file=-` (sin dejarlos en historial); opción A base vacía / opción B backup local → restore en Neon → verificación de saldos (FR-007)
- [X] T023 [US1] [manual] Ejecutar quickstart V1 (bootstrap + `terraform apply`), cargar secretos y V2 (primer `infra/deploy.sh`, más la prueba de migración fallida en una rama descartable)
- [ ] T024 [US1] [manual] Ejecutar quickstart V3 (carga inicial elegida), V4 (HTTPS, mismo origen, cookie `Secure; HttpOnly; SameSite=Lax`) y V8 solo con el dueño; tras ≥ 30 min sin uso verificar que la primera carga no termina en error y, si se agota el tiempo, que la app muestra el mensaje con código de referencia y permite reintentar (caso borde de la spec, comportamiento de 003); anotar tiempos en frío/caliente en specs/004-production-deploy/quickstart.md › Resultados (SC-002)

**Checkpoint**: la app funciona en producción para el dueño. **No invitar a nadie** hasta completar US2, US3 y US4.

---

## Phase 4: User Story 2 - Solo los invitados pueden crear cuenta (Priority: P1)

**Goal**: registro rechazado (403 `registration_invite_only`) para emails fuera de la lista; abierto en dev/test si la lista está vacía.

**Independent Test**: quickstart V5; tests de integración de registro.

### Tests for User Story 2 ⚠️

- [X] T025 [P] [US2] Tests unitarios en backend/tests/unit/application/test_auth.py (ampliar): con `is_invited` que rechaza → `RegistrationClosedError` sin tocar el repositorio (no consulta duplicados); invitado con mayúsculas/espacios → se registra; sin `is_invited` (None) → registro abierto como hoy (data-model.md › Invitación). Ver fallar
- [X] T026 [P] [US2] Tests en backend/tests/integration/api/test_register_invite_consent.py (nuevo; parte invitación): lista configurada + email no invitado → 403 Problem `code=registration_invite_only` con título "El registro es solo por invitación" y sin fila en `users`; no invitado que ya existe → también 403 (no 409); invitado duplicado → 409 `duplicate_email`; el email no aparece en logs ni spans (reusar helper de centinelas de 003). Ver fallar

### Implementation for User Story 2

- [X] T027 [US2] Agregar `RegistrationClosedError(DomainError)` en backend/src/finanzas/domain/errors.py y su mapeo a 403 `registration_invite_only` en backend/src/finanzas/api/errors.py
- [X] T028 [US2] En backend/src/finanzas/application/auth.py: `AuthService` recibe `is_invited: Callable[[str], bool] | None`; `register` lo consulta con el email normalizado antes de buscar duplicados; T025 en verde
- [X] T029 [US2] En backend/src/finanzas/api/deps.py construir `is_invited` desde `settings.invited_emails` según la regla de data-model.md › Invitación (None si vacía fuera de producción); T026 (parte invitación) en verde
- [X] T030 [P] [US2] En frontend/src/features/auth/RegisterPage.tsx mostrar "El registro es solo por invitación" ante 403 `registration_invite_only`; test en frontend/tests/unit/auth.test.tsx (ampliar)
- [X] T031 [US2] Documentar en infra/README.md › Secretos cómo agregar/quitar invitados (nueva versión de `FINANZAS_INVITED_EMAILS` + `gcloud run services update finanzas --update-secrets` + destruir versión anterior) (research.md › R11)

**Checkpoint**: registro cerrado probado localmente.

---

## Phase 5: User Story 3 - Configuración insegura no arranca (Priority: P1)

**Goal**: en `production`, `Settings()` falla listando todas las variables inválidas sin mostrar valores.

**Independent Test**: quickstart L2; tests unitarios por regla.

### Tests for User Story 3 ⚠️

- [X] T032 [P] [US3] Tests en backend/tests/unit/test_settings_production.py: partiendo de una config de producción válida, una prueba parametrizada por regla de research.md › R9 (cookie_secure false; voice_note_secret ausente, corto o en blanco; cors_origins vacío, `http://`, `localhost`, `127.0.0.1`, `[::1]`; invited_emails vacío; database_url SQLite; data_controller_name/contact vacíos; proveedor `openai` sin key) → error que nombra `FINANZAS_<VAR>` y cuyo `str(error)` **no** contiene ningún valor de prueba (ni la URL de la base ni la key, tampoco vía `input_value` de Pydantic); varias fallas a la vez → todas listadas en un solo error; `development` y `test` con la misma config → arrancan. Ver fallar

### Implementation for User Story 3

- [X] T033 [US3] Implementar `model_validator(mode="after")` en backend/src/finanzas/config.py que acumula las fallas de research.md › R9 y lanza `ValueError` con solo nombres, y agregar `hide_input_in_errors=True` a `model_config` (research.md › R9 › No filtrar valores); T032 en verde
- [X] T034 [US3] En backend/src/finanzas/main.py simplificar `_note_id_key`: el chequeo de producción ya lo hace `Settings`; mantener el fallback de desarrollo; ajustar tests existentes del note_id key si cambian de lugar (regresión de 9e21960)
- [X] T035 [US3] Verificar quickstart L2 y que un deploy con un secreto faltante deja la revisión nueva fallida y la anterior atendiendo (documentar en infra/README.md › Deploy y rollback)

**Checkpoint**: producción no arranca mal configurada.

---

## Phase 6: User Story 4 - Autorización de datos y política visible (Priority: P1)

**Goal**: registro con casilla no premarcada y versión aceptada guardada en `data_consents`; política pública en `/privacidad` servida por `GET /api/v1/legal/data-policy`.

**Independent Test**: quickstart V6; tests de contrato, integración y frontend.

### Tests for User Story 4 ⚠️

- [X] T036 [P] [US4] Extender backend/tests/contract/test_openapi_contract.py con el delta de specs/004-production-deploy/contracts/openapi.yaml (`Registration.accepted_policy_version` requerido, `GET /legal/data-policy` sin seguridad, códigos `registration_invite_only` y `policy_version_outdated`). Ver fallar
- [X] T037 [P] [US4] Tests en backend/tests/integration/api/test_register_invite_consent.py (parte autorización): sin `accepted_policy_version` → 422; versión distinta de la vigente → 409 `policy_version_outdated` sin fila en `users`; versión vigente → 201 y fila en `data_consents` con data-model.md › DataConsent.policy_version y DataConsent.accepted_at (reloj inyectado); si falla el insert de la autorización no queda el usuario (misma transacción, data-model.md › DataConsent.user_id). Ver fallar
- [X] T038 [P] [US4] Tests en backend/tests/integration/api/test_data_policy_api.py: `GET /api/v1/legal/data-policy` sin sesión → 200 con `version`, `effective_date`, `controller` desde settings, los 4 encargados y todas las secciones obligatorias de data-model.md › DataPolicy.sections; `Cache-Control: no-cache`. Ver fallar
- [X] T039 [P] [US4] Tests en frontend/tests/unit/auth.test.tsx (ampliar) y frontend/tests/unit/policy.test.tsx (nuevo): la casilla aparece sin marcar con enlace a `/privacidad`; sin marcar, el envío se bloquea con mensaje; al marcar se envía la `version` obtenida de la política; 409 `policy_version_outdated` recarga la política y pide aceptar de nuevo; la página de política renderiza secciones y encargados y es accesible sin sesión. Ver fallar
- [X] T040 [P] [US4] Actualizar frontend/tests/e2e (spec de registro existente o nuevo frontend/tests/e2e/register.spec.ts): registro marcando la casilla y visita a `/privacidad` sin sesión. Ver fallar
- [X] T041 [US4] Crear helper `registerUser(page, …)` en frontend/tests/e2e/helpers.ts que completa el registro marcando la casilla de autorización y usarlo en todos los specs que hoy van a `/register` (accounts.spec.ts, a11y.spec.ts y demás); en a11y.spec.ts verificar que la casilla tiene etiqueta accesible y sin violaciones axe. Ver fallar los e2e actuales tras T049 y pasar a verde con el helper

### Implementation for User Story 4

- [X] T042 [US4] Migración backend/migrations/versions/0003_data_consents.py (upgrade/downgrade) con la tabla de data-model.md › DataConsent (DataConsent.user_id PK+FK `ON DELETE CASCADE`, DataConsent.policy_version, DataConsent.accepted_at); probar upgrade/downgrade en SQLite y Postgres
- [X] T043 [US4] Agregar `DataConsent` en backend/src/finanzas/domain/users.py, `PolicyVersionOutdatedError` (ConflictError) en backend/src/finanzas/domain/errors.py con mapeo 409 en backend/src/finanzas/api/errors.py, `DataConsentModel` en backend/src/finanzas/infrastructure/models.py y repositorio `consents` en backend/src/finanzas/infrastructure/repositories.py (+ puerto en domain/ports)
- [X] T044 [US4] Crear backend/src/finanzas/application/data_policy.py con data-model.md › DataPolicy.version (`CURRENT_POLICY_VERSION`), DataPolicy.effective_date, DataPolicy.processors y DataPolicy.sections (ids obligatorios), y DataPolicy.controller (texto en español, claro, siguiendo ADR 0005: finalidades, datos, voz no almacenada ni usada para identificar, derechos con plazos 10/15 días hábiles, encargados y países, retención 90 días, seguridad, cambios) y una función que inyecta DataPolicy.controller desde settings
- [X] T045 [US4] Actualizar el registro de usuarios en los tests existentes para enviar `accepted_policy_version=CURRENT_POLICY_VERSION`: backend/tests/helpers.py (`register`) y las llamadas directas a `/auth/register` en backend/tests/integration/test_redaction_all.py, backend/tests/integration/test_log_redaction.py y backend/tests/integration/api/test_auth_api.py; agregar a test_redaction_all.py los casos nuevos (registro rechazado por invitación, `GET /legal/data-policy`) para FR-020. Debe quedar listo antes de T046 para que la suite siga en verde
- [X] T046 [US4] En backend/src/finanzas/application/auth.py: `register(…, accepted_policy_version)` valida contra `CURRENT_POLICY_VERSION` y agrega `DataConsent` en la misma unidad de trabajo; en backend/src/finanzas/api/schemas.py agregar `Registration.accepted_policy_version` y `DataPolicyOut`; crear backend/src/finanzas/api/routes/legal.py y registrarlo en main.py; T036–T038 en verde
- [X] T047 [US4] Regenerar frontend/src/api/schema.d.ts desde el OpenAPI del backend
- [X] T048 [US4] Crear frontend/src/features/legal/api.ts (query de la política) y frontend/src/features/legal/PolicyPage.tsx; agregar ruta pública `/privacidad` en frontend/src/routes.tsx y enlace en el pie o en Login/Registro
- [X] T049 [US4] En frontend/src/features/auth/RegisterPage.tsx: casilla no premarcada obligatoria (zod), enlace a `/privacidad`, envío de `accepted_policy_version`, manejo de 409; T039, T040 y T041 en verde
- [X] T050 [US4] Documentar en infra/README.md › Carga inicial cómo crear la fila `data_consents` del dueño si se migran sus datos (comando en `finanzas.ops.users` de US5 o SQL documentado)

**Checkpoint**: autorización y política cumplen FR-015–FR-017.

---

## Phase 7: User Story 7 - IP real en el límite de login (Priority: P2)

**Goal**: el limitador de login usa la IP del cliente según `TRUSTED_PROXY_HOPS` contando desde la derecha de `X-Forwarded-For`.

**Independent Test**: quickstart V7; tests unitarios.

### Tests for User Story 7 ⚠️

- [X] T051 [P] [US7] Tests en backend/tests/unit/api/test_client_ip.py: hops=0 → `request.client.host` aunque haya XFF; hops=1 con `XFF: "1.2.3.4, 9.9.9.9"` → `9.9.9.9`; hops=2 → `1.2.3.4`; menos entradas que hops o XFF vacío/malformado → `request.client.host`; espacios recortados. Test de integración en backend/tests/integration/api/test_auth_api.py (ampliar): con hops=1, dos IPs distintas a la derecha tienen contadores separados y cambiar la entrada izquierda no reinicia el contador (research.md › R10). Ver fallar

### Implementation for User Story 7

- [X] T052 [US7] Crear backend/src/finanzas/api/client_ip.py y usarlo en backend/src/finanzas/api/routes/auth.py (login) con `settings.trusted_proxy_hops`; T051 en verde
- [ ] T053 [US7] [manual] Ejecutar quickstart V7 en producción; si Cloud Run agrega más de una entrada, ajustar `TRUSTED_PROXY_HOPS` en infra/terraform/run.tf y anotar el resultado en research.md › R10

**Checkpoint**: límite de login correcto detrás del proxy.

---

## Phase 8: User Story 5 - Derechos del titular y soporte (Priority: P2)

**Goal**: comandos `python -m finanzas.ops.users export|delete|reset-password` probados y documentados.

**Independent Test**: quickstart V13; tests de integración en Postgres.

### Tests for User Story 5 ⚠️

- [X] T054 [P] [US5] Tests en backend/tests/integration/ops/test_ops_users.py (marker `postgres`, y SQLite donde aplique) con dos usuarios con cuentas, categorías, movimientos (uno anulado) y transferencias: `export` produce JSON con el formato de data-model.md › Exportación de datos (montos enteros en unidades menores junto a su moneda, nunca float), solo datos del usuario pedido; `delete` sin `--confirm` igual al email falla sin borrar; con confirmación borra usuario, sesiones, data_consents y datos financieros, y los saldos del otro usuario no cambian (data-model.md › Eliminación de cuenta); `reset-password` imprime una contraseña de ≥ 16 caracteres una sola vez, el login funciona con ella, las sesiones previas quedan inválidas y la contraseña no aparece en logs capturados; email inexistente → código de salida ≠ 0 sin revelar nada más. Ver fallar

### Implementation for User Story 5

- [X] T055 [US5] Crear backend/src/finanzas/ops/users.py (argparse, misma config/engine que la app, repositorios y hasher existentes; `consent --email E` para la carga inicial de T050) siguiendo research.md › R13; `export` con el formato de data-model.md › Exportación de datos y `delete` según data-model.md › Eliminación de cuenta; T054 en verde
- [X] T056 [US5] Completar infra/README.md › Procedimientos del titular: cuándo correr en local vs en el job `finanzas-ops` (export y reset-password solo en local, porque la salida del job va a Cloud Logging), plazos legales (10/15 días hábiles), canal para entregar la contraseña temporal, registro de la solicitud atendida
- [ ] T057 [US5] [manual] Ejecutar quickstart V13 en producción con un usuario de prueba invitado temporalmente; medir y anotar en quickstart.md › Resultados el tiempo de operador de cada procedimiento (SC-007: < 30 min)

**Checkpoint**: solicitudes del titular resolubles en < 30 min (SC-007).

---

## Phase 9: User Story 6 - Operación segura y con costo controlado (Priority: P2)

**Goal**: copias diarias con alerta, restauración probada, logs 90 días con severidad, trazas en Phoenix Cloud autenticadas, presupuesto y tope de IA.

**Independent Test**: quickstart V9–V12 y V14.

### Tests for User Story 6 ⚠️

- [X] T058 [P] [US6] Test en backend/tests/unit/infrastructure/test_logging.py: cada línea JSON incluye `severity` (`INFO`, `WARNING`, `ERROR`) coherente con el nivel (research.md › R16). Ver fallar
- [X] T059 [P] [US6] Test en backend/tests/unit/infrastructure/test_tracing_attributes.py (ampliar): `setup_tracing(endpoint, headers)` pasa los headers parseados (`k=v,k2=v2`) al exportador OTLP, usa `schedule_delay_millis=1000` y registra `force_flush`/`shutdown` al apagar; sin headers funciona como hoy (research.md › R17). Ver fallar
- [X] T060 [P] [US6] Test de regresión en backend/tests/unit/infrastructure/test_openai_adapters.py (ampliar): un error de cuota/tope de gasto del proveedor (`openai.RateLimitError` con `insufficient_quota`) en STT e intérprete se traduce en `VoiceProviderError` (502 `voice_provider_error`, mensaje "El servicio de voz no está disponible…") sin exponer el texto del proveedor; y en backend/tests/integration/api/test_voice_api.py, con el proveedor fallando, las demás operaciones (crear movimiento, ver saldo) siguen respondiendo (caso borde de la spec). Si ya pasa, queda como regresión

### Implementation for User Story 6

- [X] T061 [P] [US6] Agregar procesador `severity` en backend/src/finanzas/infrastructure/logging.py; T058 en verde
- [X] T062 [P] [US6] Pasar `settings.otel_headers` y el `schedule_delay` en backend/src/finanzas/infrastructure/tracing.py y llamar al flush en el apagado (lifespan) en backend/src/finanzas/main.py; T059 en verde
- [X] T063 [P] [US6] Crear infra/terraform/backups.tf: bucket `finanzas-backups-<project>` (`us-east1`, acceso uniforme, sin público, lifecycle borrar a 35 días), job `finanzas-backup` con volumen GCS en `/backups` y comando `python -m finanzas.ops.backup backup /backups/finanzas-$(date)…` (vía `sh -c`), `google_cloud_scheduler_job` diario 03:00 `America/Bogota` que invoca el job con la cuenta `finanzas-scheduler` (research.md › R15)
- [X] T064 [P] [US6] Crear infra/terraform/monitoring.tf: canal de notificación email (`owner_email`) y alerta por ejecución fallida de `finanzas-backup` (research.md › R15)
- [X] T065 [P] [US6] Crear infra/terraform/logging.tf: `google_logging_project_bucket_config` de `_Default` con `retention_days = 90` (research.md › R16)
- [X] T066 [P] [US6] Crear infra/terraform/budget.tf: `google_billing_budget` USD 5/mes con umbrales 0,5/0,9/1,0 al email del dueño (variable `billing_account`) (research.md › R18, spec SC-008)
- [X] T067 [US6] Completar infra/README.md › Copias y restauración (restaurar en una branch de Neon y comparar saldos), Diagnóstico (consultas de Cloud Logging por `jsonPayload.ref` y por `user_id` + hora; Phoenix Cloud), Costos (límite mensual en OpenAI con key y proyecto de producción, revisión del presupuesto) y DPA de proveedores (Google Cloud, Neon, OpenAI, Arize)
- [ ] T068 [US6] [manual] `terraform apply` de lo nuevo y ejecutar quickstart V9 (copia + restauración con saldos iguales), V10 (alerta por copia fallida), V11 (diagnóstico < 5 min), V12 (Phoenix rechaza sin credenciales) y V14 (presupuesto y tope de OpenAI)

**Checkpoint**: operación cubierta; listo para invitar.

---

## Phase 10: Polish & Cross-Cutting Concerns

- [X] T069 [P] Crear docs/adr/0006-infra-como-codigo-y-servicio-unico.md (Terraform en el mismo repo, servicio único API+SPA, migraciones en job, Phoenix Cloud; alternativas descartadas: repo aparte, LB, Firebase Hosting) y enlazarlo en docs/adr/README.md
- [X] T070 [P] Actualizar docs/adr/0004-cloud-gcp.md (estado: desplegado; región `us-east1`/`aws-us-east-1`; Phoenix Cloud) y marcar en docs/adr/0005-proteccion-datos.md los ítems cumplidos (autorización, política, derechos por procedimiento, transmisión con DPA, HTTPS)
- [X] T071 [P] Actualizar CHANGELOG.md (versión nueva: producción, registro por invitación, autorización y política, cambio incompatible en `POST /auth/register` bajo la excepción de la constitución 1.1.0 (IV)) y README.md (sección Producción con enlace a infra/README.md; "Depurar un reporte" con la variante de Cloud Logging)
- [ ] T072 Correr la suite completa (backend con cobertura ≥ 80 % y dominio ≥ 90 %, mypy, ruff, pip-audit; frontend lint, typecheck, test, build, audit; e2e) y `terraform fmt -check`/`validate` (quickstart L1, L5); abrir el PR con el checklist de cumplimiento de la constitución 1.1.0 en la descripción (incluye la excepción de IV y las justificaciones de Complexity Tracking)
- [ ] T073 [manual] Invitar a los 2 usuarios (agregar emails al secreto) y ejecutar quickstart V8 completo con los 3 usuarios; anotar SC-001 y SC-002 en quickstart.md › Resultados

### Arize sin DPA: minimización y autorización (2026-12-08)

Arize AX Free no ofrece DPA autoservicio y el dueño decide no pedirlo. Base legal de la
transmisión: autorización expresa del titular en la política (Decreto 1377, art. 24–25), y a
Arize solo llegan datos técnicos sin identificador de usuario. Debe estar desplegado antes de T073.

- [X] T074 [US6] Quitar `user.id` de los spans (raíz en backend/src/finanzas/infrastructure/logging.py y `voice.outcome` en backend/src/finanzas/api/routes/voice.py) y de `ROOT_ATTRIBUTES` en tracing.py; tests primero: backend/tests/unit/infrastructure/test_tracing_attributes.py (catálogo y `user.id` descartado), backend/tests/integration/test_request_tracing.py y test_voice_outcome_api.py (ningún span lleva `user.id`; el log sí conserva `user_id`)
- [X] T075 [US4] Política 1.1: la sección de encargados distingue Google Cloud, Neon y OpenAI (acuerdo de tratamiento de datos) de Arize AX (sin acuerdo; transmisión con autorización del titular; solo datos técnicos sin identificar al usuario); subir `CURRENT_POLICY_VERSION` y fecha en backend/src/finanzas/application/data_policy.py, test en backend/tests/integration/api/test_data_policy_api.py
- [X] T076 [P] Documentar: specs/003-traceability-voice-quality/data-model.md (`user.id` retirado de spans por 004; filtro por usuario solo en logs, luego `ref` en trazas), research.md › R17 de 004, docs/adr/0005-proteccion-datos.md (Arize sin DPA, minimización y autorización), infra/README.md › DPA de proveedores (fechas: Google Cloud y Neon por referencia 2026-12-08, OpenAI firmado 2026-12-08, Arize no aplica) y Diagnóstico
- [ ] T077 Suite backend y frontend en verde; PR a `main`; redeploy antes de T073

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sin dependencias. T001 antes de cualquier `terraform apply`.
- **Foundational (Phase 2)**: depende de Setup; bloquea todas las historias.
- **US1 (Phase 3)**: depende de Foundational. Sus tareas de código (T009–T015) no dependen de la nube; T023–T024 requieren T016–T022.
- **US2, US3, US4, US7 (Phases 4–7)**: dependen solo de Foundational; independientes entre sí en código. US4 y US2 tocan `auth.py`, `RegisterPage.tsx` y el mismo archivo de test: hacerlas en secuencia (US2 → US4).
- **US5 (Phase 8)**: depende de Foundational; T050 (US4) usa el subcomando `consent` de T055.
- **US6 (Phase 9)**: código independiente; T068 requiere US1 desplegado.
- **Polish (Phase 10)**: T073 requiere US1–US4 desplegados (y idealmente US5–US7).

### Puerta para invitar usuarios

US1 + US2 + US3 + US4 desplegados y verificados (V1–V6). US5–US7 recomendados antes de T073.

### Parallel Opportunities

- Setup: T002–T005 en paralelo.
- US1: T009/T010 en paralelo; T013, T016, T017, T018, T019 en paralelo.
- US2–US7 (código): un desarrollador por historia en paralelo, salvo US2→US4 en secuencia.
- US6: tests T058–T060 en paralelo; luego T061–T066 en paralelo.
- Polish: T069–T071 en paralelo.

## Parallel Example: User Story 4

```bash
# Tests primero, en paralelo:
Task: "T036 contrato delta 004 en backend/tests/contract/test_openapi_contract.py"
Task: "T038 política pública en backend/tests/integration/api/test_data_policy_api.py"
Task: "T039 casilla y página de política en frontend/tests/unit/"
# Luego migración → modelo → política → helpers de tests → servicio/API → cliente → frontend (T042 → T043 → T044 → T045 → T046 → T047 → T048/T049)
```

## Implementation Strategy

### MVP first

1. Setup + Foundational.
2. US1 → desplegar y usar solo el dueño (checkpoint).
3. US2 → US3 → US4 (todas P1) → redeploy → **puerta para invitar**.
4. US7, US5, US6 (P2) → T073: invitar y validar con los 3 usuarios.

### Notas

- Cada tarea de código: test rojo → implementación → verde → refactor.
- Commits Conventional (`feat:`, `chore(infra):`, `docs:`) por tarea o grupo lógico.
- Las tareas [manual] crean recursos con costo o manejan secretos: las ejecuta el dueño.
