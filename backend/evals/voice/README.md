# Calidad del registro por voz: evaluación y deriva

Nada de esto corre en CI ni de forma periódica (spec 003 FR-014). Las trazas no guardan el
contenido de las notas: solo conteos, versiones y nombres de campos.

| Herramienta | Qué hace | Costo |
|---|---|---|
| `drift_report.py` | Tasa de corrección por campo y de descarte, por versión, leída de Phoenix | 0 |
| `run_eval.py` | Corre las frases de `cases.yaml` contra el intérprete real (desde texto) | centavos |

## Cuándo actuar (alarma)

Revisa el reporte de deriva de vez en cuando (por ejemplo, cada semana con uso real):

```bash
cd backend && uv run python -m evals.voice.drift_report --since 7d
uv run python -m evals.voice.drift_report --since 30d   # periodo de referencia
```

Hay alarma si ocurre cualquiera de estas cosas:

1. La tasa de corrección de un campo es **más del doble** que en el periodo anterior, con al
   menos 10 notas confirmadas en el periodo.
2. Un usuario reporta que la voz interpreta mal algo (búscalo primero por código o por usuario
   y hora: README del repo › Depurar un reporte).
3. Cambia el modelo de STT o del intérprete, o cambian sus instrucciones (`PROMPT_VERSION`,
   `SCHEMA_VERSION`, `STT_PROMPT_VERSION`).

## Qué hacer ante una alarma

1. **Ubicar la versión.** En el reporte, ¿la subida coincide con otra fila (otro
   `llm.model_name` o `prompt.version`)? Si es así, el cambio es nuestro o el proveedor cambió
   de snapshot.
2. **Distinguir transcripción de interpretación.** En Phoenix, filtra `voice.draft` del
   periodo:
   - `transcript.words` bajo o `voice.result = silence` → problema de audio o STT;
   - `draft.account_resolved = false` o muchos `draft.null_fields` → interpretación.
3. **Repetir la evaluación:**

   ```bash
   cd backend && uv run python -m evals.voice.run_eval --input-price <USD/1M> --output-price <USD/1M>
   ```

   Compárala con el último resultado en `results/`. Si el caso reportado no está cubierto,
   agrégalo antes a `cases.yaml` (sin datos reales de nadie: inventa nombres y montos).
4. **Corregir y versionar.** Si cambias el prompt o el esquema, sube su versión (el test
   `tests/unit/infrastructure/test_prompt_versions.py` lo exige) y vuelve a correr la
   evaluación.
5. **Anotar en Phoenix** (opcional), para ver la corrección por nota en la UI:

   ```bash
   uv run python -m evals.voice.drift_report --since 7d --annotate
   ```

## Dónde queda el resultado

- Evaluaciones: `results/<fecha>.md` (o `<fecha>-stt.md` para migraciones de STT), con
  commit.
- Reporte de deriva: pégalo en el PR o issue que motivó la revisión.
