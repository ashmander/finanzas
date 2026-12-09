# Research: Despliegue a producción del MVP para usuarios invitados

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Fecha**: 2026-12-07

Precios y límites de proveedores: aproximados a la fecha; la tarea de verificación (T-verify en
tasks) los confirma antes del primer `apply`.

## R1. Infraestructura como código: Terraform en `infra/` (mismo repo)

- **Decision**: Terraform (≥ 1.9, compatible con OpenTofu) en `infra/terraform/`, un solo
  entorno (`prod`), estado remoto en un bucket GCS con versionado creado a mano una vez
  (`infra/README.md › bootstrap`). Solo el provider `google` (+ `google-beta` si algún recurso lo
  exige). `apply` lo corre el dueño desde su máquina; CI solo corre `fmt -check` y `validate`.
- **Rationale**: clarificación de la spec (2026-12-07). ~15 recursos, un solo dueño: repetible y
  revisable en el mismo PR que el cambio de app (FR-006).
- **Alternatives**: scripts `gcloud` (sin estado ni diff, drift silencioso); repo aparte
  (separa cambios que van juntos); Pulumi (otra dependencia y lenguaje de más).

## R2. Lo que Terraform no gestiona

- **Decision**:
  - **Valores de secretos**: Terraform crea los `google_secret_manager_secret` vacíos; los
    valores se cargan con `gcloud secrets versions add` (nunca en el estado ni en `tfvars`).
  - **Imagen desplegada**: el servicio y los jobs declaran `lifecycle { ignore_changes = [image] }`
    (y anotaciones de cliente); la imagen la cambia `infra/deploy.sh`.
  - **Neon y Arize AX**: se crean a mano (free tier, un proyecto cada uno) y se documentan;
    solo su URL/credencial entra a Secret Manager.
- **Rationale**: secretos fuera del estado (constitución V); deploy y Terraform no se pisan.
  El provider de Neon disponible es de la comunidad: no compensa para un solo proyecto.
- **Alternatives**: `google_secret_manager_secret_version` con valor en `tfvars` (queda en
  estado en texto plano); provider de Neon (dependencia comunitaria para 1 recurso).

## R3. Cómputo y origen único: un servicio Cloud Run que sirve API + SPA

- **Decision**: una imagen multi-stage: etapa Node compila `frontend/dist`; etapa Python la
  copia y FastAPI la sirve cuando `FINANZAS_STATIC_DIR` está definido (archivos con hash →
  `Cache-Control: public, max-age=31536000, immutable`; `index.html` y fallback SPA para rutas
  que no empiezan por `/api` → `no-cache`). Un solo servicio Cloud Run `finanzas`:
  `min-instances=0`, `max-instances=1`, `concurrency=40`, 1 vCPU / 512 MiB, startup CPU boost,
  sonda de arranque en `/api/v1/health`, región `us-east1`.
- **Rationale**: mismo origen sin balanceador (FR-001) y sin CORS real; la URL `*.run.app` ya
  es HTTPS (HTTP → redirección) y sirve si no hay dominio propio. `max-instances=1` por los
  límites en memoria (FR-004). En dev nada cambia: Vite + proxy.
- **Alternatives**:
  - Dos servicios + HTTPS Load Balancer: ~USD 18/mes fijos (incumple SC-008).
  - Firebase Hosting con rewrite a Cloud Run: gratis y con CDN, pero solo reenvía la cookie
    `__session` (nuestra cookie es `session`) y suma otra plataforma.
  - nginx en el contenedor: dos procesos en un contenedor; FastAPI ya basta para 3 usuarios.

## R4. Dominio

- **Actualización 2026-12-07 (T001)**: los *domain mappings* de Cloud Run siguen en preview, Google
  dice que no están listos para producción y `us-east1` aparece entre las regiones que deben
  usar otra opción. Un dominio propio exigiría balanceador (~USD 18/mes) o Firebase Hosting
  (solo reenvía la cookie `__session`). **Decisión: URL `*.run.app`**, sin dominio propio en esta
  feature. Si se quiere dominio más adelante, es una decisión nueva (costo vs. cookie).

- **Decision**: arrancar con la URL `*.run.app`. Dominio propio opcional vía *Cloud Run domain
  mappings* (gratis, certificado administrado) si la región lo soporta; si no, se queda en
  `run.app`. `FINANZAS_CORS_ORIGINS` = el origen público final.
- **Rationale**: Assumption de la spec (dominio opcional); sin costo fijo.

## R5. Base de datos: Neon Postgres

- **Decision**: proyecto Neon free tier, Postgres 17, región AWS `us-east-1`. URL con el
  endpoint *pooled* y `sslmode=require`:
  `postgresql+psycopg://…@…-pooler…/finanzas?sslmode=require`. Pool de SQLAlchemy por defecto
  con `pool_pre_ping` (ya existe) y `pool_recycle=300` (Neon suspende tras ~5 min).
- **Rationale**: ADR 0004. `us-east1` (GCP) ↔ `us-east-1` (AWS) ≈ 10–20 ms. Escala a cero; la
  primera conexión tras inactividad tarda ~0,5–1 s (dentro de SC-002).
- **Alternatives**: Cloud SQL (USD 10–30 fijos).

## R6. Migraciones al desplegar: Cloud Run Job `finanzas-migrate`

- **Decision**: la imagen deja de correr `alembic upgrade head` en su `CMD` (solo sirve).
  `deploy.sh`: build → push → actualiza imagen del job `finanzas-migrate` → `gcloud run jobs
  execute --wait` → si falla, termina sin `gcloud run deploy`. `docker-compose.yml` pasa la
  migración a su `command:` para mantener el flujo local.
- **Configuración de los jobs**: `migrations/env.py` construye `Settings()`, así que en
  producción los jobs (`migrate`, `ops`, `backup`) pasan la misma validación que el servicio y
  reciben **el mismo env y los mismos secretos**, definidos una sola vez en Terraform (bloque
  `locals` compartido).
- **Rationale**: FR-003: la versión vieja sigue atendiendo si la migración falla; Alembic ya
  ejecuta cada migración en transacción en Postgres (no queda a medias). Las migraciones deben
  seguir siendo compatibles con la versión anterior (expand/contract), como hoy.
- **Alternatives**: migrar en el arranque (con escala a cero cada arranque consulta Alembic y
  una falla deja el servicio caído); migrar desde la laptop (depende de la máquina del dueño).

## R7. Build y despliegue

- **Decision**: `infra/deploy.sh` con `gcloud builds submit` (Cloud Build, `linux/amd64`) →
  Artifact Registry `us-east1-docker.pkg.dev/<proyecto>/finanzas/app:<git-sha>`; luego R6. Solo
  desde un árbol limpio en `main` (el script lo verifica). Despliegue automático en CI
  (Workload Identity Federation) queda para después.
- **Rationale**: la Mac es arm64; Cloud Build evita builds cruzados. Free tier de Cloud Build
  alcanza. Etiqueta por commit = rollback con `gcloud run services update-traffic`.
- **Alternatives**: `docker buildx` local (más lento, multi-arch); GitHub Actions (más setup;
  YAGNI con un dueño).

## R8. Secretos y configuración de producción

- **Decision**: Secret Manager, inyectados como variables de entorno con versión `latest`
  (resueltas al arrancar cada instancia): `FINANZAS_DATABASE_URL`, `FINANZAS_OPENAI_API_KEY`,
  `FINANZAS_VOICE_NOTE_SECRET`, `FINANZAS_INVITED_EMAILS`, `FINANZAS_OTEL_HEADERS`. Lo no
  secreto va como env en Terraform (`FINANZAS_ENV=production`, `COOKIE_SECURE=true`,
  `CORS_ORIGINS`, `STATIC_DIR`, `TRUSTED_PROXY_HOPS`, `DATA_CONTROLLER_*`, modelos y límites).
  Cuenta de servicio propia con `secretAccessor` solo sobre esos secretos.
- **Rotación**: el free tier cubre 6 *versiones activas* (habilitadas o deshabilitadas; las
  destruidas no cuentan); cada una extra cuesta ~USD 0,06/mes. Al cambiar el valor de un
  secreto: agregar versión nueva → desplegar/verificar → **destruir** la versión anterior
  (`gcloud secrets versions destroy`). Documentado en `infra/README.md`.
- **Rationale**: FR-005. 5 secretos activos ≤ 6 versiones gratis.

## R9. Validación de configuración al arrancar (FR-011–FR-013)

- **Decision**: `model_validator(mode="after")` en `Settings` que, si `env == "production"`,
  acumula **todas** las fallas y lanza un solo error con los nombres (`FINANZAS_…`), nunca los
  valores:
  - `COOKIE_SECURE` debe ser `true`;
  - `VOICE_NOTE_SECRET` ≥ 32 caracteres sin espacios alrededor (mueve el chequeo de `main.py`);
  - `CORS_ORIGINS` no vacío, todos `https://` y sin `localhost`/`127.0.0.1`/`[::1]`;
  - `INVITED_EMAILS` no vacío;
  - `DATABASE_URL` no SQLite;
  - `DATA_CONTROLLER_NAME` y `DATA_CONTROLLER_CONTACT` no vacíos (política, FR-017);
  - si `STT_PROVIDER`/`LLM_PROVIDER` = `openai`, `OPENAI_API_KEY` presente.
  En `development`/`test` no valida (FR-013).
- **No filtrar valores**: un `ValidationError` de Pydantic incluye `input_value=` con todo el
  input en texto plano (la URL de la base, la key de OpenAI). Por eso `model_config` lleva
  `hide_input_in_errors=True` y el validador lanza un `ValueError` cuyo mensaje solo lista
  nombres de variables. El test verifica que ningún valor de prueba aparezca en `str(error)`.
- **Rationale**: falla al construir `Settings`, antes de abrir la DB; el contenedor sale con
  código ≠ 0 y Cloud Run no promueve la revisión (la anterior sigue). Pydantic no imprime
  `SecretStr`; el mensaje propio solo lista nombres.

## R10. IP real del cliente detrás de Cloud Run (FR-014)

- **Decision**: función `client_ip(request, trusted_hops)` en `api`: si `trusted_hops == 0`
  (default; dev/test) usa `request.client.host`; si `n > 0` toma de `X-Forwarded-For` la
  entrada `n`-ésima desde la **derecha** (la que agregó la infraestructura propia); si hay
  menos entradas que `n`, usa `request.client.host`. Producción: `TRUSTED_PROXY_HOPS=1`
  (Cloud Run sin balanceador agrega la IP del cliente al final de XFF). Uvicorn queda con su
  default (`forwarded-allow-ips=127.0.0.1`, no reescribe nada).
- **Rationale**: la entrada más a la izquierda la controla el cliente (falsificable); la de la
  derecha la puso Google. `--forwarded-allow-ips='*'` de Uvicorn toma la izquierda: no sirve.
  Si se agrega un balanceador, `TRUSTED_PROXY_HOPS=2`.
- **Verificación**: quickstart V7 en producción (log de IP de prueba solo en esa sesión; la IP
  no va a logs normales).
- **Alternatives**: `ProxyHeadersMiddleware` de Uvicorn (falsificable con `*`).

## R11. Registro solo por invitación (FR-008–FR-010)

- **Decision**: `FINANZAS_INVITED_EMAILS` (lista JSON, en Secret Manager por ser datos
  personales), normalizada con `normalize_email` al cargar. `AuthService.register` recibe un
  `is_invited: Callable[[str], bool]`; `None`/lista vacía fuera de producción = registro
  abierto (comportamiento actual). Email no invitado → `RegistrationClosedError` → **403**
  `registration_invite_only`, antes de buscar duplicados (no revela si existe). Agregar/quitar:
  nueva versión del secreto + `gcloud run services update … --update-secrets` (nueva revisión)
  o esperar al próximo arranque en frío (versión `latest`). Los logs registran el resultado y
  el código, nunca el email (ya lo garantiza la lista blanca de 003).
- **Rationale**: sin tabla, sin migración, sin pantalla de admin (Assumption). 3 personas.
- **Alternatives**: tabla `invitations` + comando (más código; útil si crece, no hoy); códigos
  de invitación (hay que generarlos, distribuirlos y caducarlos).

## R12. Autorización Ley 1581 y política versionada (FR-015–FR-017)

- **Decision**:
  - Tabla `data_consents` (1 fila por usuario, PK `user_id`, `ON DELETE CASCADE`):
    `policy_version`, `accepted_at` (UTC). Se crea en la misma unidad de trabajo que el usuario.
  - `POST /auth/register` exige `accepted_policy_version` (string). Falta → 422 de validación;
    distinto de la vigente → **409** `policy_version_outdated` (el cliente recarga y muestra la
    política nueva).
  - La política (texto + versión + fecha de vigencia) vive en **un solo lugar**: el backend
    (`application/data_policy.py`, estructura de secciones y párrafos) y se sirve en
    `GET /api/v1/legal/data-policy` (público, sin sesión). Responsable y contacto vienen de
    `FINANZAS_DATA_CONTROLLER_NAME`/`_CONTACT`. El frontend la renderiza en `/privacidad` (ruta
    pública) y el registro usa la `version` recibida.
- **Rationale**: una sola fuente de versión y texto (FR-016) sin dependencia de Markdown en el
  frontend; el contacto no queda en el repo (Assumption). El endpoint es público por diseño
  (constitución V lo permite si es explícito; no expone datos de usuarios).
- **Alternatives**: texto en el frontend y constante en el backend (dos lugares que divergen);
  columna en `users` (mezcla; la tabla aparte permite historial a futuro sin migrar `users`).

## R13. Derechos del titular y soporte: comandos de operación

- **Decision**: `python -m finanzas.ops.users` con subcomandos, corridos por el operador como
  ejecución del job `finanzas-ops` (misma imagen, `--args`) o en local con la URL de Neon:
  - `export --email E [--out F]`: JSON (UTF-8, indentado) con usuario (email, zona, fecha de
    alta), autorización, cuentas, categorías propias, movimientos (incluye anulados) y
    transferencias; montos enteros en unidades menores + moneda (data-model.md › Exportación de datos). Solo filtra por `user_id`.
  - `delete --email E --confirm E`: borra en una transacción (cascada de `users`); imprime
    conteos. Pide escribir el email dos veces.
  - `reset-password --email E`: genera una contraseña temporal aleatoria (≥ 16 caracteres),
    la imprime **una vez** en la salida del comando (no es argumento: no queda en historial),
    guarda el hash Argon2id y borra las sesiones del usuario.
  Con el job, la salida queda en Cloud Logging: para `export` y `reset-password` se corre en
  **local** (documentado), para `delete` sirve cualquiera.
- **Rationale**: FR-018/FR-019 con procedimientos manuales (Assumption); reusa repositorios y
  hasher; probado con tests de integración.
- **Constitución I**: eliminar movimientos contradice "nunca borrado"; se justifica por el
  derecho de supresión (Ley 1581) en *Complexity Tracking*.

## R14. Encabezados de seguridad para la SPA

- **Decision**: el middleware actual aplica `default-src 'none'` a todo; se separa:
  - `/api/*`: igual que hoy.
  - SPA y estáticos: `default-src 'self'; script-src 'self'; style-src 'self';
    img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; base-uri 'none';
    form-action 'self'; frame-ancestors 'none'` + `Permissions-Policy: microphone=(self),
    camera=(), geolocation=()`.
  - Todas en producción: `Strict-Transport-Security: max-age=31536000` (sin `preload`).
- **Rationale**: la SPA necesita cargar sus scripts y el grabador usa micrófono y `blob:`.
  Verificar en la tarea que el build de Vite no requiera `'unsafe-inline'` (Tailwind v4 emite
  CSS en archivo).

## R15. Copias de la base (FR-021, FR-022)

- **Decision**: Cloud Run Job `finanzas-backup` (misma imagen) con el bucket
  `finanzas-backups-<proyecto>` montado vía volumen GCS (Cloud Storage FUSE) en `/backups`;
  ejecuta `python -m finanzas.ops.backup backup /backups/finanzas-<fecha>.dump`. Cloud Scheduler
  diario 03:00 America/Bogota. Bucket con regla de lifecycle: borrar a los 35 días; versionado
  desactivado; acceso uniforme, sin público. La imagen incluye `postgresql-client-17` (repo
  PGDG) para que `pg_dump` coincida con el servidor. Alerta de Cloud Monitoring: ejecución del
  job fallida → email al dueño. Prueba de restauración: quickstart V9 contra una *branch* de
  Neon (gratis) y comparación de saldos.
- **Rationale**: reusa `backup.py` probado; sin dependencia Python nueva (FUSE en vez de
  `google-cloud-storage`); Neon además tiene su propia historia de restauración (corta en free).
- **Alternatives**: solo PITR de Neon (ventana corta en free tier, dentro del mismo proveedor:
  no es "fuera de la base").

## R16. Logs en Cloud Logging (FR-020, FR-024)

- **Decision**: los logs JSON de stdout ya los ingiere Cloud Logging (`jsonPayload`). Se agrega
  el campo `severity` (mapeo del nivel de structlog) para filtrar por severidad. Bucket
  `_Default` con retención 90 días (Terraform `google_logging_project_bucket_config`). Búsqueda:
  `jsonPayload.ref="7K3F-9QXA"` o `jsonPayload.user_id="…" AND jsonPayload.event="request"`.
- **Rationale**: misma redacción de 003 (código igual); costo de retención extra despreciable.

## R17. Trazas: Arize AX (Phoenix Cloud cerró)

- **Actualización 2026-12-08 (T074–T076)**: Arize AX Free no ofrece DPA autoservicio y no se
  pide. Para minimizar, los spans dejan de llevar `user.id`: a Arize solo llegan datos técnicos
  (`ref`, operación, ruta, resultado, códigos, métricas de voz). Buscar por usuario se hace en
  Cloud Logging (`jsonPayload.user_id`) y de ahí a la traza por `request.ref` (cambia FR-007 de
  la 003: el filtro por usuario queda solo en logs). Base de la transmisión: autorización
  expresa en la política 1.1 (Decreto 1377, art. 24–25), que declara que Arize no tiene
  acuerdo de tratamiento.

- **Actualización 2026-12-07**: `app.phoenix.arize.com` muestra "Phoenix Cloud is now closed" y
  redirige a Arize AX. Se usa **Arize AX Free** (cuenta creada): OTLP/HTTP a
  `https://otlp.arize.com/v1/traces`, headers `arize-space-id` y `arize-api-key` (en
  `FINANZAS_OTEL_HEADERS`), proyecto por el atributo de recurso
  `openinference.project.name=finanzas`. Las convenciones OpenInference de la 003 se
  mantienen (AX las entiende). Pérdida: `drift_report.py` usa el cliente de Phoenix y no lee AX
  (docs/roadmap.md › Observabilidad independiente del proveedor). Local sigue con Phoenix en
  Docker. Lo de abajo es la decisión original.

- **Decision**: Phoenix Cloud (Arize, EE.UU.) con autenticación por API key en el header OTLP
  (`FINANZAS_OTEL_HEADERS`, secreto, pasado al `OTLPSpanExporter(headers=…)`). Exportación
  asíncrona (ya existe) con `schedule_delay` corto (1 s) y `force_flush` en el apagado: Cloud
  Run reduce la CPU fuera de una request, así que algún span puede llegar con retraso.
  **Verificado 2026-12-07** (cuenta creada, plan Free): 25.000 spans/mes, 1 GB, **15 días** de
  retención (ventana móvil). Medido: ~5 spans por request (raíz + 1 por consulta SQL); con 3
  usuarios ≈ 11k spans/mes, margen ~2×. Si se agota, solo se pierden trazas. Retención
  < 90 días aceptada: la política lo declara y los logs (90 días) tienen el mismo `ref`.
  Antes de verificarlo: retención y límites del free tier (si < 90 días, se acepta y se
  declara en la política, o se pasa a Phoenix propio en Cloud Run con base en Neon).
- **Rationale**: FR-025 sin operar otro servicio. Encargado listado en la política.
- **Alternatives**: Phoenix propio en Cloud Run (necesita almacenamiento persistente y
  autenticación propia; más costo/operación); sin trazas en prod (pierde el diagnóstico de 003).

## R18. Costos y alertas (FR-023, SC-008)

- **Decision**: `google_billing_budget` USD 5/mes con alertas al 50/90/100 % al email del
  dueño. OpenAI: proyecto y key exclusivos de producción con límite mensual (USD 5) en el
  panel (manual, documentado). Estimado: Cloud Run, Neon, Cloud Build, Scheduler (3 jobs ≤ 3
  gratis), Secret Manager, Logging: ~0; Artifact Registry > 0,5 GB y GCS: centavos (política de
  limpieza: conservar últimas 10 imágenes); OpenAI ~USD 1–2 con 3 usuarios.

## R19. Phoenix, OpenAI, GCP y Neon como encargados (política)

- **Decision**: la política lista: Google Cloud (EE.UU.), Neon (AWS EE.UU.), OpenAI (EE.UU.),
  Arize AX (EE.UU.). Aceptar los DPA de cada uno antes del despliegue (tarea manual
  con checklist). EE.UU. figura como país adecuado para la SIC (verificar lista vigente).

## Verificación 2026-12 (T001)

Consultado el 2026-12-07 en las páginas de precios oficiales (algunas versiones localizadas no
coinciden; manda la página en inglés). Con 3 usuarios todo queda dentro de los free tiers.

| Servicio | Free tier vigente | Uso estimado | Margen |
|---|---|---|---|
| Cloud Run (`us-east1`, Tier 1; facturación por request) | 180k vCPU-s, 360k GiB-s y 2M requests al mes por cuenta de facturación | ~3k requests al mes, segundos de CPU | Amplio |
| Neon Free | 100 CU-h por proyecto al mes, 1 GB de almacenamiento, 10 branches, escala a cero a los 5 min (fijo) | ~10 despertares al día × 5 min × 0,25 CU ≈ 6 CU-h al mes; datos < 50 MB | Amplio (la branch de prueba de restauración también cabe) |
| Secret Manager | 6 versiones activas (habilitadas o deshabilitadas) y 10k accesos al mes | 5 versiones; accesos solo al arrancar | Justo: destruir las versiones viejas al rotar |
| Artifact Registry | 0,5 GB por cuenta de facturación | 3 imágenes de ~150 MB comprimidas; las capas compartidas se guardan una sola vez | Justo |
| Cloud Scheduler | 3 jobs por cuenta (una versión de la página dice 93) | 1 job | Amplio |
| Cloud Build | 2.500 min al mes (e2-standard-2, pool por defecto; promocional) | ~5 min por deploy | Amplio |
| Arize AX Free | 25k spans al mes, 1 GB, 15 días (visto en la cuenta) | ~11k spans al mes | ~2× |

- **Dominio**: ver R4 (sin dominio propio).
- **SIC**: EE.UU. está en la lista de países con nivel adecuado desde la Circular Externa 005 de
  2017 (modificada por la 008/2017 y la 002/2018). Antes de invitar, revisar el numeral 3.2,
  Capítulo Tercero, Título V de la Circular Única vigente (tarea del dueño, infra/README.md ›
  DPA). No se encontró una versión consolidada posterior a 2018.
- **Pendiente de ver en vivo**: Cloud Run lista `us-east1` como Tier 1 (confirmar en la tabla
  de la página al hacer el bootstrap).
