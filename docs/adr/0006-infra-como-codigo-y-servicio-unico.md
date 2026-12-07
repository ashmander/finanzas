# ADR 0006: Infraestructura como código en el mismo repo y un solo servicio para API y SPA

- **Estado**: Aceptado
- **Fecha**: 2026-12-07
- **Feature**: [004-production-deploy](../../specs/004-production-deploy/research.md) (R1–R7, R15, R17)
- **Relacionado**: [ADR 0004](0004-cloud-gcp.md), [ADR 0003](0003-session-auth.md)

## Contexto

La app pasa de uso local a producción con tres usuarios (el dueño y dos invitados). El costo
fijo debe seguir en ~USD 0. La interfaz y la API tienen que compartir origen, porque la cookie
de sesión usa `SameSite=Lax` (ADR 0003). Hay un solo dueño y operador.

## Decisión

- **Terraform en `infra/terraform/` de este repo**, no en un repo aparte. Un cambio de
  configuración (secreto, variable) toca app e infra a la vez: un solo PR y un solo review.
  Terraform gestiona solo GCP. Los valores de los secretos se cargan con `gcloud` y nunca
  llegan al estado. Neon y Arize AX se crean a mano. El estado vive en un bucket GCS con
  versionado.
- **Un solo servicio Cloud Run** sirve la API y la SPA compilada desde la misma imagen
  (`Dockerfile` en la raíz). Así comparten origen sin balanceador. Configuración:
  `min-instances=0` y `max-instances=1`, porque los límites de login y de voz viven en memoria.
- **Migraciones en un Cloud Run Job** que `infra/deploy.sh` ejecuta antes de publicar la
  revisión. Si falla, no se despliega y la versión anterior sigue atendiendo.
- **Copias diarias** con un job, Cloud Scheduler y un bucket con retención de 35 días, más una
  alerta si una copia falla.
- **Trazas en Arize AX** (Phoenix Cloud cerró), plan Free (25k spans/mes, 15 días),
  autenticadas con headers OTLP secretos. En local sigue Phoenix en Docker.

## Alternativas descartadas

- **Repo de infra aparte**: separa cambios que van juntos. Tendría sentido con equipos o
  permisos distintos.
- **Dos servicios con HTTPS Load Balancer**: ~USD 18/mes fijos.
- **Firebase Hosting con rewrite a Cloud Run**: solo reenvía la cookie `__session`.
- **Migrar en el arranque**: con escala a cero, cada arranque revisaría las migraciones, y una
  falla dejaría el servicio caído.
- **Scripts `gcloud` sin Terraform**: no tienen estado ni diff, y la deriva pasa sin que nadie
  la vea.

## Consecuencias

- Desplegar es `infra/deploy.sh` desde `main`. El rollback cambia el tráfico a una revisión
  anterior.
- Escalar a más de una instancia exige mover los limitadores a un almacén compartido.
- Con un dominio propio detrás de un balanceador, `FINANZAS_TRUSTED_PROXY_HOPS` pasa a 2.
