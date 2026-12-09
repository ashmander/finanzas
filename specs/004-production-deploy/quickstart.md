# Quickstart / validación: Despliegue a producción del MVP

**Feature**: [spec.md](./spec.md) · Diseño: [research.md](./research.md),
[data-model.md](./data-model.md), [contracts/openapi.yaml](./contracts/openapi.yaml)

Guía de validación. Los comandos exactos viven en `infra/README.md` (se escribe en la
implementación); aquí van los escenarios y lo esperado.

## Prerrequisitos

- Proyecto GCP con facturación, `gcloud` y `terraform` (≥ 1.9) instalados y autenticados.
- Proyecto Neon (free, Postgres 17, `aws-us-east-1`) con base `finanzas`; URL *pooled*.
- Cuenta Arize AX (Free) con Space ID y API key; proyecto OpenAI de producción con key propia y límite
  mensual.
- DPA aceptados: Google Cloud, Neon, OpenAI, Arize (checklist en `infra/README.md`).

## Local (sin nube)

| # | Escenario | Comando / acción | Esperado |
|---|---|---|---|
| L1 | Suite completa | `cd backend && uv run pytest`; `cd frontend && pnpm test && pnpm e2e` | Verde, cobertura ≥ 80 % (dominio ≥ 90 %) |
| L2 | Config insegura (US3) | `FINANZAS_ENV=production uv run python -c "from finanzas.config import Settings; Settings()"` | Falla y lista `FINANZAS_COOKIE_SECURE`, `FINANZAS_VOICE_NOTE_SECRET`, `FINANZAS_CORS_ORIGINS`, `FINANZAS_INVITED_EMAILS`, … sin valores |
| L3 | Imagen de producción | `docker build -t finanzas:prod .` (raíz) y `docker run -e FINANZAS_STATIC_DIR=/app/static …` con config válida y Postgres de compose | `/` sirve la SPA, `/privacidad` y `/accounts` (recarga directa) sirven `index.html`, `/api/v1/health` 200; headers CSP/HSTS según R14 |
| L4 | Compose sigue igual | `docker compose up --build` | App en :5173 como antes; migraciones corren en el `command` |
| L5 | Terraform | `cd infra/terraform && terraform fmt -check && terraform validate` | Sin cambios / válido |

## Producción

| # | Escenario | Acción | Esperado |
|---|---|---|---|
| V1 | Bootstrap y `apply` | Pasos de `infra/README.md` (bucket de estado, `terraform apply`, cargar valores de secretos) | Servicio, jobs, bucket, scheduler, presupuesto, alerta y retención de logs creados |
| V2 | Deploy | `infra/deploy.sh` desde `main` limpio | Build → job de migración OK → nueva revisión al 100 %. Con una migración que falla a propósito (rama de prueba): el script se detiene y la revisión anterior sigue atendiendo |
| V3 | Carga inicial (FR-007) | Opción A: base vacía. Opción B: `backup` local → `restore` en Neon → crear `data_consents` del dueño (comando documentado) | B: saldos por cuenta iguales a los locales |
| V4 | HTTPS y origen único (US1) | `curl -I http://<url>` y `https://<url>` | HTTP redirige a HTTPS; SPA y `/api` en el mismo origen; cookie `Secure; HttpOnly; SameSite=Lax` |
| V5 | Invitados (US2) | Registrar email invitado (con mayúsculas/espacios) y uno no invitado | Invitado: 201; no invitado: mensaje "El registro es solo por invitación", sin fila nueva, sin email en logs |
| V6 | Autorización (US4) | Registro sin marcar casilla; `curl` a `/auth/register` sin `accepted_policy_version`; abrir `/privacidad` sin sesión | Botón bloqueado / 422; política completa visible; la fila en `data_consents` tiene versión y fecha |
| V7 | IP real (US7) | Agotar intentos de login de un email desde la red A (5 + 1) y probar desde la red B (datos móviles); repetir A con `X-Forwarded-For: 1.2.3.4` | A: 429; B: puede intentar; A con XFF falso: sigue 429 |
| V8 | Uso real (SC-001, SC-002) | Los 3 usuarios, desde celular: registro/login, gasto escrito y por voz; abrir tras ≥ 30 min sin uso | Todo en el primer intento; carga en frío < 10 s, en caliente < 2 s |
| V9 | Copia y restauración (US6) | Ejecutar `finanzas-backup` a mano; restaurar el archivo en una *branch* vacía de Neon; comparar saldos | Archivo nuevo en el bucket; saldos idénticos; < 30 min |
| V10 | Falla de copia | Ejecutar el job con URL inválida (override de env en la ejecución) | Email de alerta al dueño |
| V11 | Diagnóstico (SC-009) | Provocar un error (p. ej. transferir desde cuenta archivada), copiar el código | Encontrado en Cloud Logging (`jsonPayload.ref`) y en Arize AX en < 5 min, sin datos sensibles |
| V12 | Trazas protegidas (FR-025) | Abrir el proyecto de Arize AX sin sesión; enviar OTLP sin headers | Rechazado |
| V13 | Derechos del titular (US5) | Con un usuario de prueba: `ops users export`, `reset-password`, `delete` | Export solo con sus datos; login con la temporal y sesiones previas cerradas; borrado sin afectar a otros (saldos del resto iguales) |
| V14 | Costos | Revisar presupuesto y límite de OpenAI | Alertas al 50/90/100 % de USD 5; límite de OpenAI activo |

## Resultados

_(Se completa en T023, T024, T053 y T073: fecha, escenario, resultado y tiempos medidos.)_

### 2026-12-08 · T023 (V1, V2)

- **V1**: bootstrap (proyecto `finanzas-517201`, bucket de estado versionado), `terraform apply`
  con `-target` (APIs y 5 contenedores de secretos: 15 recursos), carga de secretos y
  `terraform apply` completo (26 recursos: servicio, jobs, bucket de copias, scheduler,
  presupuesto, alertas, IAM). OK.
- **V2, migración fallida**: el primer `infra/deploy.sh` falló en el job `finanzas-migrate`
  (exit 1): el secreto de invitados tenía comillas tipográficas y la configuración no arrancó.
  El script se detuvo antes del deploy y la revisión `finanzas-00001` (imagen de ejemplo) siguió
  atendiendo. Se acepta como evidencia del corte por migración fallida (mismo camino: el job
  termina con error → no hay deploy), en lugar de la rama descartable. Corrección: secreto con
  comillas rectas; aviso en infra/README.md › Secretos.
- **V2, deploy**: segundo `infra/deploy.sh` de `029c9df`: build → migración OK → revisión
  `finanzas-00002` al 100 %. Comprobado: `/api/v1/health` 200; `/privacidad` 200 en recarga
  directa; política 1.1 con responsable; `http://` → 302 a `https://`; HSTS y CSP de R14.
  URL: `https://finanzas-575032816939.us-east1.run.app`.

### 2026-12-08 · T024 (parcial: V3, V4)

- **V3**: opción A, base vacía. La migración del deploy creó el esquema y las categorías del
  sistema; sin datos locales importados.
- **V4**: `http://` → 302 a `https://`; SPA y `/api` en el mismo origen; HSTS y CSP presentes.
  Cookie `session` (2026-12-09, respuesta de `login` en Chrome): HttpOnly ✓, Secure ✓,
  SameSite `Lax`, Path `/api`, expira en 14 días. OK.
- **Referencia del servidor** (curl desde el equipo del dueño, sin navegador): `index` 0,17–0,24 s; login
  fallido que toca la base 2,04 s con Neon suspendido y 0,86–0,89 s después (incluye Argon2).
  Pendiente: tiempos en el celular (frío tras ≥ 30 min y caliente) y V8 solo con el dueño.
