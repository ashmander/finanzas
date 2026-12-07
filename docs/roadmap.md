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
