# Infraestructura de producción

GCP (Cloud Run, Artifact Registry, Secret Manager, Cloud Build, Scheduler, Monitoring, Logging),
Neon Postgres y Arize AX (trazas). Decisiones: [ADR 0004](../docs/adr/0004-cloud-gcp.md) y
[specs/004-production-deploy/research.md](../specs/004-production-deploy/research.md).

Terraform gestiona solo los recursos de GCP. Los **valores** de los secretos, Neon y Phoenix
Cloud se configuran a mano (research R2).

## Bootstrap

Una sola vez, con una cuenta dueña del proyecto. Antes: revisar precios y supuestos
(specs/004 tasks T001) y aceptar los DPA (sección al final).

```bash
export PROJECT_ID=finanzas-prod-XXXXXX REGION=us-east1
gcloud projects create "$PROJECT_ID"
gcloud billing projects link "$PROJECT_ID" --billing-account=XXXXXX-XXXXXX-XXXXXX
gcloud config set project "$PROJECT_ID"
gcloud services enable cloudresourcemanager.googleapis.com serviceusage.googleapis.com
gcloud auth application-default login

# Estado de Terraform: bucket con versionado (no lo gestiona Terraform)
gcloud storage buckets create "gs://finanzas-tfstate-$PROJECT_ID" --location="$REGION" \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update "gs://finanzas-tfstate-$PROJECT_ID" --versioning

cd infra/terraform
cp terraform.tfvars.example terraform.tfvars   # completar; está en .gitignore
terraform init -backend-config="bucket=finanzas-tfstate-$PROJECT_ID" -backend-config="prefix=finanzas/prod"

# 1) APIs y contenedores de secretos primero: Cloud Run no arranca con secretos sin versión
terraform apply -target=google_project_service.this -target=google_secret_manager_secret.this
```

2) Cargar los valores de los secretos (siguiente sección). 3) Aplicar todo:

```bash
terraform apply
```

`public_origin`: la URL de Cloud Run es fija, `https://finanzas-<PROJECT_NUMBER>.us-east1.run.app`
(`gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)'`), así que se conoce
antes del primer `apply`. Sin dominio propio: los *domain mappings* de Cloud Run están en
preview y no se ofrecen en `us-east1` (research R4).

El primer `apply` deja el servicio con una imagen de ejemplo; la app real llega con
`infra/deploy.sh` (Deploy y rollback).

### Servicios externos (a mano)

- **Neon**: proyecto free, Postgres 17, región `AWS us-east-1`, base `finanzas`. Copiar la URL
  **pooled** y convertirla a `postgresql+psycopg://USER:PASS@ep-…-pooler.us-east-1.aws.neon.tech/finanzas?sslmode=require`.
- **Arize AX** (Phoenix Cloud cerró): cuenta Free en https://app.arize.com, *Settings › Space
  API keys*. `otel_endpoint = "https://otlp.arize.com/v1/traces"` en `terraform.tfvars`; el
  Space ID y la API key van en el secreto `finanzas-otel-headers`. Las trazas llegan al
  proyecto `finanzas`.
- **OpenAI**: proyecto **solo de producción**, key propia y límite mensual (Costos).

## Secretos

Valores en Secret Manager, nunca en el repo, en `terraform.tfvars` ni en el historial del
shell: `read -rs` los pide sin mostrarlos ni guardarlos. Los comandos sirven en zsh (macOS) y
bash: el mensaje va con `printf`, porque en zsh `read -p` lee de un coproceso y falla.

**Comillas**: escribir las comillas de la lista de invitados en la terminal, no pegarlas desde
Notas, un chat o un documento: macOS las convierte en tipográficas (`“ ”`), el JSON no es
válido y la migración falla con `error parsing value for field "invited_emails"`. Comprobar con
`gcloud secrets versions access latest --secret=finanzas-invited-emails | head -c 2` (debe
mostrar `["`).

| Secreto | Valor |
|---|---|
| `finanzas-database-url` | URL de Neon (formato de arriba) |
| `finanzas-openai-api-key` | key del proyecto de producción de OpenAI |
| `finanzas-voice-note-secret` | aleatorio de 64 hex (`openssl rand -hex 32`) |
| `finanzas-invited-emails` | lista JSON, **incluido el dueño**: `["dueno@…","ana@…","bea@…"]` |
| `finanzas-otel-headers` | `arize-space-id=<SPACE_ID>,arize-api-key=<API_KEY>`; sin trazas: `x-unused=1` (Cloud Run exige una versión) |

```bash
add_secret() { printf '%s: ' "$1"; read -rs v; echo; printf '%s' "$v" | gcloud secrets versions add "$1" --data-file=-; unset v; }
add_secret finanzas-database-url
add_secret finanzas-openai-api-key
openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add finanzas-voice-note-secret --data-file=-
add_secret finanzas-invited-emails
add_secret finanzas-otel-headers
```

Las instancias leen la versión `latest` al arrancar: tras cambiar un secreto, forzar una
revisión nueva con `gcloud run services update finanzas --region=us-east1 --update-labels=rev=$(date +%s)`
(o esperar al próximo arranque en frío).

### Invitados

Solo los emails de `finanzas-invited-emails` pueden registrarse (spec 004 US2); quitar uno no
afecta a una cuenta ya creada. Para agregar o quitar:

```bash
gcloud secrets versions access latest --secret=finanzas-invited-emails   # lista actual
add_secret finanzas-invited-emails                                       # lista nueva completa
gcloud run services update finanzas --region=us-east1 --update-labels=rev=$(date +%s)
```

Luego destruir la versión anterior (Rotación). Un email fuera de la lista ve "El registro es
solo por invitación"; el email rechazado no queda en logs ni trazas.

### Rotación

Secret Manager regala 6 versiones activas por cuenta de facturación (habilitadas **o**
deshabilitadas; las destruidas no cuentan). Al cambiar un valor:

1. `printf '%s' "$NUEVO" | gcloud secrets versions add NOMBRE --data-file=-`
2. Desplegar o forzar una revisión nueva y verificar que la app funciona.
3. `gcloud secrets versions list NOMBRE` y `gcloud secrets versions destroy <versión-anterior> --secret=NOMBRE`.

## Deploy y rollback

Desde `main` limpio y sincronizado con `origin/main`:

```bash
PROJECT_ID=finanzas-prod-XXXXXX infra/deploy.sh
```

1. Cloud Build construye la imagen (raíz `Dockerfile`, `linux/amd64`) y la sube con la etiqueta
   del commit.
2. El job `finanzas-migrate` corre `alembic upgrade head`. **Si falla, el script termina sin
   desplegar** y la revisión actual sigue atendiendo.
3. Actualiza la imagen de los jobs `finanzas-ops` y `finanzas-backup`.
4. Despliega la revisión nueva; Cloud Run solo le pasa tráfico si su sonda de arranque
   (`/api/v1/health`) responde. Con una configuración inválida la app no arranca (spec 004
   US3) y la revisión anterior sigue atendiendo.

Rollback (el script imprime el comando con la revisión anterior):

```bash
gcloud run revisions list --service=finanzas --region=us-east1
gcloud run services update-traffic finanzas --region=us-east1 --to-revisions=<revisión>=100
```

Las migraciones son compatibles con la versión anterior (solo agregan); un rollback de código
no requiere revertir la base.

### Verificar tras desplegar (quickstart V4, SC-002)

```bash
U=https://finanzas-<PROJECT_NUMBER>.us-east1.run.app
curl -s -o /dev/null -w '%{http_code}\n' "$U/api/v1/health"          # 200
curl -sI "$U/" | grep -iE 'strict-transport|content-security'       # HSTS y CSP
curl -sI "http://${U#https://}/" | grep -i '^location'              # → https://
```

**Cookie de sesión** (después de registrarte): la cookie `session` tiene `Path=/api`, así que
DevTools › Application › Cookies no la lista para la página (`/`). En Chrome de escritorio:
DevTools › Network, cerrar sesión y entrar de nuevo › petición `login` › Cookies › Response
cookies: `session` con ✓ Secure, ✓ HttpOnly, SameSite `Lax` y Path `/api`. Desde la terminal,
sin mostrar el valor de la cookie (zsh y bash):

```bash
printf 'Email: '; read E; printf 'Contraseña: '; read -rs P; echo
printf '{"email":"%s","password":"%s"}' "$E" "$P" \
  | curl -si -X POST "$U/api/v1/auth/login" -H 'content-type: application/json' --data-binary @- \
  | grep -i '^set-cookie' | sed 's/=[^;]*;/=…;/'
unset P
```

**Tiempos** (SC-002: en caliente < 2 s, en frío < 10 s y sin error). Frío = tras ≥ 30 min sin uso
(Cloud Run escala a cero y Neon se suspende a los 5 min). La medida que cuenta es la del
celular: cronómetro desde que tocas la app hasta que se ven los saldos; luego recargar para la
medida en caliente. Como referencia del servidor, un login fallido toca la base sin credenciales
reales (responde 401; no repetirlo más de 3 veces seguidas por el límite de intentos):

```bash
curl -s -o /dev/null -w 'index %{time_total}s\n' "$U/"
curl -s -o /dev/null -w 'base %{http_code} %{time_total}s\n' -X POST "$U/api/v1/auth/login" \
  -H 'content-type: application/json' -d '{"email":"probe@example.com","password":"probe-password-x"}'
```

## Carga inicial

Elegir una opción antes de invitar a nadie (FR-007):

- **A. Base vacía**: el primer deploy migra la base (incluye las categorías del sistema); el
  dueño se registra como cualquier invitado y acepta la política.
- **B. Traer los datos locales**: solo desde el PostgreSQL de `docker compose` (un `.db` de
  SQLite no se puede restaurar en Postgres; en ese caso, opción A).

  ```bash
  # 1. Copia local (pg_dump del contenedor de Postgres, formato custom)
  mkdir -p backups
  docker compose exec -T db pg_dump -U finanzas --format=custom finanzas > backups/local.dump
  # 2. Restaurar en Neon con la imagen de producción (trae pg_restore 17)
  docker build -t finanzas:prod .
  printf 'URL de Neon: '; read -rs NEON_URL; echo
  docker run --rm -v "$PWD/backups:/b" -e FINANZAS_DATABASE_URL="$NEON_URL" finanzas:prod \
    python -m finanzas.ops.backup restore /b/local.dump
  # 3. Autorización del dueño (no pasó por el registro)
  docker run --rm -e FINANZAS_DATABASE_URL="$NEON_URL" finanzas:prod \
    python -m finanzas.ops.users consent --email dueno@example.com
  unset NEON_URL
  ```

  Verificar: el resumen de saldos en producción coincide con el local, cuenta por cuenta.

## Procedimientos del titular

Ley 1581: consultas (copia de datos) en **≤ 10 días hábiles**, reclamos (rectificar, suprimir,
revocar) en **≤ 15**. Llegan al contacto de la política. Anotar cada solicitud (fecha, tipo,
fecha de respuesta) en un registro privado, sin copiar los datos del usuario.

Comandos (`python -m finanzas.ops.users`), con la imagen de producción y la URL de Neon:

```bash
docker build -t finanzas:prod .
printf 'URL de Neon: '; read -rs NEON_URL; echo
ops() { docker run --rm -i -v "$PWD/backups:/b" -e FINANZAS_DATABASE_URL="$NEON_URL" finanzas:prod python -m finanzas.ops.users "$@"; }
```

| Solicitud | Comando | Dónde |
|---|---|---|
| Copia de sus datos | `ops export --email E --out /b/E.json` | **Local** (la salida tiene datos personales y no debe ir a Cloud Logging). Enviar el JSON por un canal privado y borrarlo después. |
| Eliminar cuenta | `ops delete --email E --confirm E` | Local o job: `gcloud run jobs execute finanzas-ops --region=us-east1 --args=finanzas.ops.users,delete,--email,E,--confirm,E` |
| Olvidó su contraseña | `ops reset-password --email E` | **Local**. Imprime una contraseña temporal una sola vez y cierra sus sesiones; entregarla por el canal acordado (no por el mismo email si se sospecha acceso indebido) y pedir que la cambie. |
| Usuario migrado sin autorización | `ops consent --email E` | Local (Carga inicial). |

La eliminación borra en una transacción la cuenta, sus sesiones, su autorización y todos sus
movimientos; los demás usuarios no cambian. Las copias de seguridad la conservan hasta 35 días
(se informa en la política).

`unset NEON_URL` al terminar.

## Copias y restauración

- Job `finanzas-backup`, diario a las 03:00 (America/Bogota) por Cloud Scheduler:
  `pg_dump --format=custom` al bucket `finanzas-backups-<proyecto>`, que borra los archivos a
  los 35 días.
- Si una ejecución falla llega un email (alerta "Copia de la base fallida").
- Copia manual: `gcloud run jobs execute finanzas-backup --region=us-east1 --wait`.

**Probar la restauración** (spec 004 V9; repetir cada 6 meses):

1. En Neon, crear una *branch* vacía (`Branches › New branch › Schema only`, o una base nueva)
   y copiar su URL.
2. Descargar la última copia y restaurarla ahí:

   ```bash
   gcloud storage ls "gs://finanzas-backups-$PROJECT_ID/" | tail -1
   gcloud storage cp "gs://finanzas-backups-$PROJECT_ID/<archivo>.dump" backups/
   printf 'URL de la branch: '; read -rs TEST_URL; echo
   docker run --rm -v "$PWD/backups:/b" -e FINANZAS_DATABASE_URL="$TEST_URL" finanzas:prod \
     python -m finanzas.ops.backup restore /b/<archivo>.dump
   ```

3. Comparar saldos por cuenta entre producción y la branch (mismo resultado):

   ```sql
   select a.user_id, a.name, a.initial_balance_minor + coalesce(sum(t.signed_amount_minor), 0)
   from accounts a left join transactions t on t.account_id = a.id
   group by a.id order by a.user_id, a.name;
   ```

4. Borrar la branch y el archivo local.

**Restaurar producción** (desastre): detener el tráfico
(`gcloud run services update finanzas --region=us-east1 --max-instances=0`), restaurar en la
base de producción con el mismo comando, volver a `--max-instances=1` y verificar los saldos.

## Diagnóstico

Mismo flujo que en local (README › Depurar un reporte), con Cloud Logging y Arize AX.
Los logs se guardan 90 días y las trazas 15 (plan Free de Arize AX); ninguno tiene montos, descripciones, nombres de cuenta, emails
ni transcripciones.

- **Con el código** que vio el usuario (`7K3F-9QXA`):

  ```bash
  gcloud logging read 'jsonPayload.ref="7K3F-9QXA"' --freshness=30d --format=json
  ```

  En Arize AX (proyecto `finanzas` › Tracing): filtrar por el atributo `request.ref = 7K3F-9QXA`.
- **Sin código**: obtener el id interno del usuario en la consola SQL de Neon
  (`select id from users where email = '…';`) y filtrar por usuario y hora:

  ```bash
  gcloud logging read 'jsonPayload.event="request" AND jsonPayload.user_id="<id>"' --freshness=2d \
    --format='table(timestamp, jsonPayload.operation, jsonPayload.outcome, jsonPayload.error_code, jsonPayload.ref)'
  ```

  Las trazas no llevan el usuario (spec 004 T074): con el `ref` de esa tabla se abre la traza en
  Arize AX.

- **Reporte de deriva de voz** (`backend/evals/voice/drift_report.py`): usa el cliente de
  Phoenix y no lee Arize AX; en producción la deriva se revisa en la UI de AX hasta la spec de
  observabilidad independiente del proveedor (docs/roadmap.md).
- Errores inesperados: `gcloud logging read 'severity>=ERROR' --freshness=1d`.

## Costos

Esperado con 3 usuarios: **~USD 1–2/mes** (casi todo OpenAI); costo fijo ~0 (free tiers de
Cloud Run, Neon, Scheduler, Secret Manager y Logging; Artifact Registry guarda 3 imágenes).

- **Presupuesto** GCP: USD 5/mes con emails al 50, 90 y 100 % (`budget.tf`). Es una alerta, no
  un tope: si llega, revisar en *Billing › Reports* qué servicio creció.
- **OpenAI**: proyecto y key solo de producción; en *Settings › Limits* fijar un tope mensual
  (p. ej. USD 5). Al alcanzarlo, las notas de voz responden "El servicio de voz no está
  disponible" y el resto de la app sigue funcionando.
- **Secret Manager**: 6 versiones activas gratis; destruir las viejas al rotar (Secretos).

## DPA de proveedores

Antes de invitar a terceros (ADR 0005, transmisión internacional), aceptar y guardar fecha:

| Proveedor | Dónde | Aceptado |
|---|---|---|
| Google Cloud | Cloud Data Processing Addendum, incluido en los términos de Google Cloud | Por referencia, verificado 2026-12-08 |
| Neon | Databricks DPA, incluido por los Neon Platform Terms | Por referencia, verificado 2026-12-08 |
| OpenAI | Formulario de DPA (Docusign) | Firmado 2026-12-08 |
| Arize AX | Sin DPA (Free); solo datos técnicos sin `user.id`; autorización en la política 1.1 | No aplica |

Guardar la evidencia (PDF del DPA o copia firmada, con fecha) fuera del repo.

Verificar también que EE.UU. sigue en la lista de países adecuados de la SIC (Circular Única,
Título V, Capítulo Tercero, numeral 3.2; incluido desde la Circular Externa 005 de 2017).
