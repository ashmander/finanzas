# Roadmap

Ideas acordadas para próximas features, antes de su spec (`/speckit-specify`). Al especificar
una feature, sus ítems pasan a `specs/NNN-*/spec.md` y se quitan de aquí.

## 003 — Calidad del registro por voz

Origen: medición con notas reales de la 002
([resultados](../backend/evals/voice/results/2026-12-06-2.md)) y decisiones del 2026-12-04.

**Trazabilidad de deriva** (sin guardar transcripciones, Ley 1581 / ADR 0005):

- Feedback por campo al confirmar: qué campos cambió el usuario respecto al borrador (sin
  valores) → tasa de corrección por campo como señal de deriva, también como anotación en
  Phoenix.
- Versionar todo en los spans: snapshots fechados de modelos (STT y LLM), versión de prompt y
  esquema, MIME/navegador, rango de duración, n.º de cuentas/categorías, palabras de la
  transcripción, campos nulos; atributos OpenInference para ver costo en Phoenix.
- Repetir la evaluación de 30 frases solo ante alarma.

**Interpretación** (requiere ampliar `evals/voice/cases.yaml` y repetir la evaluación):

- "Transferí X a [persona/comercio]" es un **gasto**: una transferencia solo es entre cuentas
  propias del usuario (T050, nota 10).
- Nombres de cuenta cortos ("Nu") se transcriben mal ("Nube") pese a ir como pista (T050, notas
  3 y 6).

**No gastar notas en grabaciones inútiles** (solo frontend, costo 0):

- Botón **Cancelar** durante la grabación: descarta el audio sin enviarlo ni contar cuota.
- **Detección de silencio** en el navegador (nivel de audio con Web Audio): si nunca supera un
  umbral o la nota dura < 1 s, no se envía ("No escuché nada").
- Descartado: no contar notas ininteligibles en la cuota (el proveedor cobra igual; la cuota es
  el tope de gasto) y cancelar después de enviar (el proveedor ya cobra).

**Proveedor**:

- Migrar `gpt-4o-mini-transcribe` antes de su retiro (2027-02-26, por confirmar); ver
  [research.md › R3](../specs/002-voice-entries/research.md).
