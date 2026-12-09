# Roadmap

Ideas acordadas para próximas features, antes de su spec (`/speckit-specify`). Al especificar
una feature, sus ítems pasan a `specs/NNN-*/spec.md` y se quitan de aquí.

## Observabilidad independiente del proveedor (acordado 2026-12-07)

Hoy las trazas van a Arize AX (Phoenix Cloud cerró en 2026) y en local a Phoenix. El
**transporte ya es estándar**: OTLP, endpoint y headers
por configuración. Lo acoplado es la **semántica** y las **herramientas**.

Objetivo: poder cambiar de proveedor (LangSmith, Langfuse, Grafana Tempo, Phoenix propio)
cambiando configuración y, como mucho, un adaptador, sin tocar casos de uso ni rutas.

Alcance:

- **Revisión de código** para inventariar el acoplamiento. Punto de partida:
  - atributos OpenInference (`openinference.span.kind`, tokens, `llm.*`) escritos
    directamente en `api/routes/voice.py`, `infrastructure/ai/openai_stt.py`,
    `infrastructure/ai/openai_interpreter.py` e `infrastructure/logging.py`;
  - nombres de Phoenix en docstrings de `infrastructure/tracing.py` y en `config.py`.
- **Atributos semánticos neutrales** (`tracing.llm_call(model, tokens, …)`) y un mapeo a la
  convención del proveedor en un único lugar, idealmente OpenTelemetry GenAI.
- **Reporte de deriva** (`backend/evals/voice/drift_report.py`), que hoy usa
  `arize-phoenix-client`: leer las trazas detrás de un puerto, o desde los logs, que ya llevan
  `ref` y resultados.
- **Prueba de humo** contra un segundo proveedor para validar el cambio. La política de datos
  lista al encargado de trazas: cambiar de proveedor sube su versión.

Fuera de alcance: cambiar de proveedor ahora. Arize AX sigue siendo el elegido
(research 004 › R17).

Urgencia: el reporte de deriva hoy **no funciona en producción** (lee Phoenix, no AX).

## Pulido de producción (acordado 2026-12-09)

Siguiente spec tras la 004. Sale de lo visto al desplegar y operar la 004.

- **Arranque en frío bajo 10 s (SC-002 de la 004).** Medido en producción el 2026-12-09: la
  primera respuesta tras escalar a cero tarda 6–12 s (2 de 4 arranques > 10 s), sin contar
  `/me` y `/summary`. Reparto del peor caso: contenedor 2–5 s, imports de Python 2–6 s,
  sonda de arranque 1–2 s. Medidas sin costo: sonda cada 1 s; arrancar con `uvicorn` en vez de
  `fastapi run`; medir imports (`python -X importtime`) y cargar en diferido lo que solo usa la
  voz (OpenAI, OpenInference). Descartado: `min-instances=1` (≈ USD 10+/mes, rompe el
  presupuesto de USD 5).
- **Despliegue continuo con GitHub Actions.** Al hacer merge en `main`: build, push a Artifact
  Registry, job de migración y deploy (lo mismo que `infra/deploy.sh`). Autenticación con
  Workload Identity Federation (sin llaves de cuenta de servicio en GitHub). **Aprobación del
  dueño antes de desplegar** (environment `production` con revisor requerido, o
  `workflow_dispatch`). Verificar: si los revisores requeridos están disponibles en repos
  privados con el plan actual de GitHub; minutos de Actions y de Cloud Build gratis; que la
  limpieza de imágenes (3 versiones) mantenga Artifact Registry en el free tier.
- **Eliminar cuenta desde la app.** Hoy es un procedimiento del operador (`ops users delete`).
  Botón "Eliminar cuenta" con confirmación (escribir el email o la contraseña) que borra todo
  en cascada (cuentas, movimientos, transferencias, categorías propias, sesiones, consentimiento,
  uso de voz) y cierra la sesión. Exportar mis datos desde la app va en el mismo flujo de
  derechos del titular (ADR 0005).
- **Nueva aceptación al cambiar la política.** Si un usuario aceptó una versión anterior, pedir
  la vigente al iniciar sesión y guardar la nueva fila de autorización (hallazgo de la revisión
  del PR #6; hoy no aplica porque todos aceptaron la 1.1).
- **Cambio de contraseña desde la app** (hoy solo `ops users reset-password`).
- **Incidentes de seguridad**: procedimiento para avisar a la SIC y a los titulares (pendiente
  en ADR 0005).
