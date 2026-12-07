# Quickstart: validar trazabilidad, depuración y calidad del registro

**Feature**: [spec.md](./spec.md) · Catálogo de campos: [data-model.md](./data-model.md) ·
Contrato: [contracts/openapi.yaml](./contracts/openapi.yaml)

## Requisitos

- `docker compose up --build` → app en http://localhost:5173, Phoenix en http://localhost:6006.
- Un usuario con dos cuentas COP ("Bancolombia", "Nu") y una cuenta archivada ("Vieja").
- Para voz real: `FINANZAS_STT_PROVIDER=openai`, `FINANZAS_LLM_PROVIDER=openai` y la API key en
  `backend/.env`. Para todo lo demás no hace falta.

## Pruebas automatizadas (sin red ni costo)

```bash
cd backend && uv run pytest            # incluye redacción de logs y spans (SC-004)
cd frontend && pnpm test && pnpm e2e   # referencia en errores, grabador
```

## Escenario 1 — Error reportado con código (US1, SC-001, SC-002)

1. En la app, transfiere 10.000 de "Bancolombia" a "Vieja" (archivada).
2. **Esperado**: el error muestra `Código: XXXX-XXXX · <hora>`. Anota el código.
3. Logs:

   ```bash
   docker compose logs backend --no-log-prefix | jq -c 'select(.ref=="XXXX-XXXX")'
   ```

   **Esperado**: una línea `request` con `operation=create_transfer`,
   `outcome=business_error`, `error_code=account_archived`, `user_id`, `status=422` y
   `duration_ms`, sin montos ni nombres de cuenta.
4. Phoenix › proyecto `default` › Spans, filtro `attributes['request']['ref'] == 'XXXX-XXXX'`.
   **Esperado**: un span `POST /api/v1/transfers` en estado ERROR con `error.code` y sus hijos
   de base de datos (sentencias con `?`/`%(…)s`, sin valores).

## Escenario 2 — Búsqueda sin código (US1 escenario 3)

1. Obtén el id del usuario: `docker compose exec db psql -U finanzas -c "select id from users
   where email='…'"`.
2. Filtra:

   ```bash
   docker compose logs backend --no-log-prefix --since 1h \
     | jq -c 'select(.event=="request" and .user_id=="<id>") | {timestamp,operation,outcome,error_code,ref}'
   ```

   y en Phoenix `attributes['user']['id'] == '<id>'`.
   **Esperado**: todas las operaciones de esa hora, exitosas y fallidas.

## Escenario 3 — Error inesperado (US1 escenario 4)

Con el backend en modo dev, fuerza un 500 (p. ej. detén la base: `docker compose stop db` y
crea un movimiento).
**Esperado**: la UI muestra el mensaje genérico con código; el log `unhandled_exception` trae
`error_code` (clase), `error_where` y la pila **sin** el mensaje original; el span tiene
`error.type` y `error.where`.

## Escenario 4 — Sin conexión (FR-006)

Con la app abierta, `docker compose stop backend` y guarda un gasto.
**Esperado**: "No se pudo conectar con el servidor…" con código y hora. Buscar ese código en
los logs no devuelve nada (no llegó).

## Escenario 5 — Nota de voz trazada y corregida (US2, SC-005, SC-006)

1. Graba "pagué 20 mil con la Nu en Rappi". Cambia la categoría en el borrador y confirma.
2. Phoenix: abre la traza `POST /api/v1/voice-drafts`.
   **Esperado**: `voice.draft` con `client.browser`, `audio.duration_bucket`,
   `transcript.words`, `draft.*`, `context.*`; hijos `voice.transcribe` y `voice.interpret`
   con `llm.model_name`, `prompt.version`, tokens y **costo** calculado por Phoenix.
3. Busca `name == "voice.outcome"`. **Esperado**: `voice.decision=confirmed`,
   `corrected.category=true`, `corrected.count=1` y un link a la nota.
4. Graba otra nota y descártala. **Esperado**: `voice.outcome` con `voice.decision=discarded`.

Si Phoenix no muestra costo para el modelo de STT: *Settings › Models › Add*, con el patrón del
modelo y su precio por 1M de tokens.

## Escenario 6 — Tasa de corrección (US3)

```bash
cd backend && uv run python -m evals.voice.drift_report --since 7d
uv run python -m evals.voice.drift_report --since 7d --annotate   # anota en Phoenix
```

**Esperado**: tabla de % de corrección por campo y % de descarte, por versión de modelo y
prompt. Con `--annotate`, los spans `voice.draft` muestran la anotación `correction`.

## Escenario 7 — Interpretación (US4, SC-007)

```bash
cd backend && uv run python -m evals.voice.run_eval   # cuesta centavos; solo ante alarma o cambio
```

**Esperado**: casos nuevos de "transferí a [tercero]" → gasto, y de nombres parecidos ("Nube" →
"Nu", "Davis" → "Davi", dos candidatas → aclaración) ≥ 90 %; los 30 originales sin regresión.
Guardar el resultado en `evals/voice/results/`.

## Escenario 8 — Grabador (US5, SC-008)

Con la pestaña Network abierta:

| Acción | Esperado | Request a `/voice-drafts` |
|---|---|---|
| Grabar y tocar **Cancelar** | vuelve a idle | ninguna |
| Grabar 3 s sin hablar | "No escuché nada" | ninguna |
| Tocar y soltar (< 1 s) | "No escuché nada" | ninguna |
| Hablar hasta 15 s → **Descartar** | vuelve a idle | ninguna |
| Hablar hasta 15 s → **Enviar** | borrador | una |

La cuota mostrada solo baja en la última fila.

## Escenario 9 — Retención (FR-010)

`docker compose config | grep -E "RETENTION|max-file|max-size"` →
`PHOENIX_DEFAULT_RETENTION_POLICY_DAYS: "90"` y las opciones de log del backend.

## Escenario 10 — Migración de STT (US6)

Tras cambiar `FINANZAS_STT_MODEL`, repetir la evaluación con notas reales y comparar con
`evals/voice/results/2026-12-06-2.md`. Phoenix muestra el nuevo `llm.model_name` en
`voice.transcribe`.

## Resultados de validación

### SC-009 — sobrecarga del tracing (T052, 2026-12-06)

Backend en Docker contra la misma base. "on" exporta a Phoenix (`FINANZAS_OTEL_ENDPOINT`);
"off" es el mismo contenedor sin endpoint (spans no-op). 600 requests por medición tras 20 de
calentamiento, 3 rondas alternadas, latencia vista por el cliente (ms):

| Operación | off (media) | on (media) | Diferencia |
|---|---|---|---|
| `GET /accounts` | 3,60 | 4,04 | +0,44 ms (+12 %) |
| `POST /transactions` | 4,15 | 4,57 | +0,42 ms (+10 %) |

**SC-009 (≤ 5 %) no se cumple en términos relativos.** En absoluto son ~0,4 ms por operación,
imperceptibles para el usuario (la intención del criterio: "no hace perceptiblemente más lenta
la app"). Decisión pendiente: redefinir SC-009 en absoluto (p. ej. ≤ 2 ms por operación) u
optimizar (p. ej. sin spans de SQL en operaciones de lectura).
