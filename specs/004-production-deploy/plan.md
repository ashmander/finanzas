# Implementation Plan: Despliegue a producción del MVP para usuarios invitados

**Branch**: `feat/004-production-deploy` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/004-production-deploy/spec.md`

## Summary

La app se despliega en GCP como **un solo servicio Cloud Run** (`us-east1`, escala a cero,
máximo 1 instancia) que sirve la API y la SPA compilada desde la misma imagen, así que comparten
origen y la cookie de sesión funciona sin balanceador. La base es Neon Postgres (`us-east-1`).
Los secretos van en Secret Manager. Toda la infraestructura está en Terraform, en `infra/` de
este repo. Un script de deploy construye con Cloud Build, migra con un Cloud Run Job y solo
después publica la nueva revisión.

Cambios en la app:

- **Arranque**: en producción la app se niega a arrancar si la configuración es insegura.
- **Registro**: solo emails invitados (lista en un secreto). Exige aceptar la política vigente,
  y la autorización se guarda en `data_consents`.
- **Política de datos**: la sirve un endpoint público; la página `/privacidad` la muestra.
- **Login**: el límite de intentos usa la IP real tomada de `X-Forwarded-For` (contando desde
  la derecha).
- **Encabezados**: CSP propia para la SPA.
- **Comandos de operación**: exportar datos, eliminar cuenta y restablecer contraseña.

Operación:

- Copias diarias con un job, un scheduler y un bucket con retención de 35 días, más una alerta
  si fallan.
- Logs en Cloud Logging con retención de 90 días.
- Trazas en Arize AX (Phoenix Cloud cerró) con Space ID y API key.
- Presupuesto con alertas y tope de gasto en OpenAI.

Detalle y alternativas en [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript 5.x strict (frontend), HCL de
Terraform ≥ 1.9.

**Primary Dependencies**:

- Sin dependencias runtime nuevas en Python ni en el frontend. La SPA se sirve con
  `StaticFiles` de Starlette.
- Imagen: `postgresql-client-17` (repo PGDG) para `pg_dump`/`pg_restore` del job de copias.
- Infra: Terraform con el provider `hashicorp/google` (y `google-beta` si hace falta).
- Herramientas del operador: `gcloud` y `terraform`.

**Storage**:

- Neon Postgres 17. Migración `0003_data_consents`.
- Bucket GCS de copias con lifecycle de 35 días.
- Bucket GCS para el estado de Terraform, con versionado (bootstrap manual).

**Testing**:

- pytest:
  - validación de `Settings` en producción (una prueba por regla, mensaje sin valores);
  - registro con y sin invitación (403 antes del 409 de duplicado);
  - autorización (422, 409 por versión, fila creada en la misma transacción);
  - `GET /legal/data-policy` (secciones y encargados obligatorios);
  - `client_ip` con distintos hops y XFF falsificado;
  - SPA: fallback, caché e `index.html`;
  - encabezados por tipo de ruta (CSP API/SPA, HSTS solo en producción);
  - `ops users` export/delete/reset-password (Postgres, aislamiento entre usuarios, sesiones
    borradas);
  - campo `severity` en logs.
- Contrato con el delta.
- Vitest: casilla no premarcada, versión enviada, mensajes 403/409 y página de política.
- Playwright: registro con autorización y política pública. En CI corre con lista de
  invitados vacía (registro abierto).
- Terraform: `fmt -check` y `validate` en CI.
- Lo de nube se valida con el [quickstart](./quickstart.md).

**Target Platform**: Cloud Run (contenedor Linux `amd64`) y navegadores móviles y de escritorio.

**Project Type**: web application (API + SPA), más `infra/`.

**Performance Goals**: SC-002. En caliente las pantallas cargan en < 2 s; en frío en < 10 s
(arranque del contenedor ~2–4 s, activación de Neon ~1 s, CPU boost al arrancar).

**Constraints**:

- Costo fijo ~USD 0 (< USD 1 sin dominio); alerta de presupuesto en USD 5 (SC-008).
- Una sola instancia, por los límites en memoria.
- Secretos fuera del repo, del estado de Terraform y de la imagen.
- Misma redacción de logs y trazas que en 003.
- El flujo local (compose y Vite) no cambia.

**Scale/Scope**:

- 3 usuarios.
- App: 1 tabla nueva, 1 endpoint nuevo, 1 campo nuevo en el registro, 1 página pública y 1
  módulo `ops` nuevo.
- Infra: ~15 recursos de Terraform y 2 scripts (`deploy.sh` y bootstrap).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio | Cumplimiento en este plan | Estado |
|---|---|---|
| I. Integridad Financiera | No cambia cálculos ni movimientos. La exportación usa montos enteros en unidades menores junto a su moneda (data-model.md › Exportación de datos). Excepción: eliminar la cuenta borra movimientos (derecho de supresión), justificado abajo. La restauración se valida comparando saldos. | ⚠️ justificado |
| II. Test-First | Cada regla nueva (configuración, invitación, autorización, IP, encabezados, SPA y comandos `ops`) lleva un test que primero falla. Tests deterministas: reloj inyectado y XFF construido en el test. Lo de nube se valida en el quickstart, no en CI. | ✅ |
| III. Capas | Invitación y autorización en `application/auth.py`. `DataConsent` en `domain`. Repositorio en `infrastructure`. `client_ip`, encabezados y SPA en `api`/`main`. La política es contenido en `application`. Los comandos `ops` usan los repositorios y la unidad de trabajo. | ✅ |
| IV. Contrato primero | Delta en [contracts/openapi.yaml](./contracts/openapi.yaml) y cliente TS regenerado en el mismo PR. El campo obligatorio en el registro es incompatible y se queda en `/api/v1` por la excepción de la constitución 1.1.0 (IV): el único consumidor es la SPA servida desde la misma imagen. Documentado en el contrato y en CHANGELOG. | ✅ |
| V. Seguridad y privacidad | Cubre HTTPS y HSTS, cookie `Secure`, registro cerrado, IP real para el límite de login, secretos en Secret Manager y validación de configuración al arrancar. Phoenix con API key. Copias diarias con restauración probada. Logs con 90 días y la misma redacción. Único endpoint público nuevo: la política, que no tiene datos de usuarios. | ✅ |
| VI. Tipado / calidad | `mypy --strict`, ruff y TS strict sin cambios. `terraform fmt` y `validate` en CI. Pre-commit con `terraform fmt`. | ✅ |
| VII. Observabilidad | Agrega `severity` a los logs. Health como sonda de arranque. La falla de una copia se ve por alerta. Errores de configuración explícitos al arrancar. | ✅ |
| VIII. Simplicidad | Un solo servicio, sin balanceador ni CDN. Invitados en configuración, sin tabla ni pantalla de administración. Procedimientos manuales en vez de UI. Deploy por script, sin CD. Dependencias nuevas: Terraform (aclarado en la spec) y `postgresql-client` en la imagen, justificadas abajo. | ⚠️ justificado |

**Resultado pre-research**: PASS con justificaciones. **Re-check post-diseño**: PASS. El diseño
no agrega dependencias runtime ni servicios fuera de los listados.

Riesgos aceptados:

- R10: el número de hops confiables depende de la topología. Si se agrega un balanceador hay
  que cambiar `TRUSTED_PROXY_HOPS`; se verifica en V7.
- R17: Cloud Run limita la CPU fuera de las requests, así que algún span puede llegar tarde y
  no se pierden datos de negocio. La retención del plan Free de Arize AX (15 días) quedó confirmada antes
  del deploy.
- R11: cambiar la lista de invitados requiere una nueva revisión o un arranque en frío.

## Project Structure

### Documentation (this feature)

```text
specs/004-production-deploy/
├── plan.md              # This file
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   └── openapi.yaml     # Phase 1 (delta)
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
Dockerfile                               # nuevo: imagen de producción multi-stage (SPA + API + pg client)
docker-compose.yml                       # migración en `command:` del backend
.github/workflows/ci.yml                 # + job terraform fmt/validate; build de la imagen de prod
.pre-commit-config.yaml                  # + terraform_fmt
infra/
├── README.md                            # bootstrap, apply, secretos, deploy, rollback, DPA, procedimientos
├── deploy.sh                            # build (Cloud Build) → migrate job → deploy
└── terraform/
    ├── versions.tf / providers.tf / backend.tf
    ├── variables.tf / terraform.tfvars.example
    ├── apis.tf                          # servicios de GCP habilitados
    ├── iam.tf                           # cuentas de servicio (app, jobs, scheduler)
    ├── registry.tf                      # Artifact Registry + limpieza
    ├── secrets.tf                       # secretos (sin valores)
    ├── run.tf                           # servicio finanzas + jobs migrate, backup, ops
    ├── backups.tf                       # bucket + lifecycle + scheduler
    ├── monitoring.tf                    # alerta de job fallido, canal email
    ├── logging.tf                       # retención 90 días
    ├── budget.tf                        # presupuesto USD 5
    └── outputs.tf
backend/
├── Dockerfile                           # se mantiene para compose (dev)
├── .env.example                         # + variables nuevas (data-model › Settings)
├── migrations/versions/0003_data_consents.py
├── src/finanzas/
│   ├── config.py                        # nuevas variables + validador de producción (R9)
│   ├── main.py                          # quita _note_id_key prod check (pasa a Settings), SPA, headers por ruta
│   ├── domain/
│   │   ├── users.py                     # DataConsent
│   │   └── errors.py                    # RegistrationClosedError, PolicyVersionOutdatedError
│   ├── application/
│   │   ├── auth.py                      # register: invitación + autorización
│   │   └── data_policy.py               # nuevo: texto versionado de la política
│   ├── infrastructure/
│   │   ├── models.py / repositories.py  # DataConsentModel, consents repo
│   │   ├── db.py                        # pool_recycle
│   │   ├── logging.py                   # severity
│   │   └── tracing.py                   # headers OTLP, schedule_delay, flush al apagar
│   ├── api/
│   │   ├── client_ip.py                 # nuevo (R10)
│   │   ├── static.py                    # nuevo: SPA + caché (R3)
│   │   ├── schemas.py                   # Registration.accepted_policy_version, DataPolicyOut
│   │   └── routes/{auth.py, legal.py}   # legal.py nuevo
│   └── ops/
│       └── users.py                     # nuevo: export, delete, reset-password (R13)
└── tests/
    ├── unit/test_settings_production.py
    ├── unit/api/test_client_ip.py
    ├── integration/api/test_register_invite_consent.py
    ├── integration/api/test_data_policy_api.py
    ├── integration/api/test_spa_and_headers.py
    ├── integration/ops/test_ops_users.py         # marker postgres
    └── contract/test_openapi_contract.py         # + delta 004

frontend/
├── src/
│   ├── api/schema.d.ts                  # regenerado
│   ├── routes.tsx                       # + /privacidad (pública)
│   └── features/
│       ├── auth/RegisterPage.tsx        # casilla no premarcada + enlace; 403/409
│       └── legal/{PolicyPage.tsx, api.ts}  # nuevo
└── tests/
    ├── unit/auth.test.tsx (ampliar) / policy.test.tsx
    └── e2e/helpers.ts (registerUser) + specs que registran usuarios

docs/adr/0006-infra-como-codigo-y-servicio-unico.md   # nuevo
docs/adr/0004-cloud-gcp.md                            # estado: desplegado; Firebase/LB descartados
docs/adr/0005-proteccion-datos.md                     # marcar ítems cumplidos
CHANGELOG.md / README.md                              # producción, operación
```

**Structure Decision**: se mantiene `backend/` + `frontend/` y se agrega `infra/` en la raíz.
La imagen de producción usa un `Dockerfile` en la raíz porque necesita los dos proyectos; el
`backend/Dockerfile` sigue para compose. La lógica nueva respeta las capas existentes; los
comandos de operación van en `finanzas/ops`, junto a `backup.py`.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| I. Borrar movimientos al eliminar una cuenta | Derecho de supresión de la Ley 1581 (FR-018); los datos son del titular, no de terceros | Anonimizar y conservar: el usuario pide eliminar sus datos y no hay obligación legal de retener |
| VIII. Terraform (herramienta nueva) | Infra repetible y revisable (FR-006); aclarado en la spec | Scripts `gcloud`: sin estado ni diff, deriva silenciosa |
| VIII. `postgresql-client-17` en la imagen | `pg_dump` y `pg_restore` del mismo major que Neon para las copias (FR-021) | `google-cloud-storage` + dump propio: más código; cliente 15 de Debian: no puede volcar un servidor 17 |
