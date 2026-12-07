# Infraestructura de producción

GCP (Cloud Run, Artifact Registry, Secret Manager, Cloud Build, Scheduler, Monitoring, Logging),
Neon Postgres y Phoenix Cloud. Decisiones: [ADR 0004](../docs/adr/0004-cloud-gcp.md) y
[specs/004-production-deploy/research.md](../specs/004-production-deploy/research.md).

Terraform gestiona solo los recursos de GCP. Los **valores** de los secretos, Neon y Phoenix
Cloud se configuran a mano (research R2).

## Bootstrap

_(T022)_

## Secretos

_(T022, T031)_

### Rotación

Secret Manager regala 6 versiones activas por cuenta de facturación (habilitadas **o**
deshabilitadas; las destruidas no cuentan). Al cambiar un valor:

1. `printf '%s' "$NUEVO" | gcloud secrets versions add NOMBRE --data-file=-`
2. Desplegar o forzar una revisión nueva y verificar que la app funciona.
3. `gcloud secrets versions list NOMBRE` y `gcloud secrets versions destroy <versión-anterior> --secret=NOMBRE`.

## Deploy y rollback

_(T022, T035)_

## Carga inicial

_(T022, T050)_

## Procedimientos del titular

_(T056)_

## Copias y restauración

_(T067)_

## Diagnóstico

_(T067)_

## Costos

_(T067)_

## DPA de proveedores

_(T067)_
