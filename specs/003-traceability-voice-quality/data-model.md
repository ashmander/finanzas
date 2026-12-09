# Data Model: Trazabilidad, depuración y calidad del registro

**Feature**: [spec.md](./spec.md) · **Research**: [research.md](./research.md)

La feature **no agrega tablas ni migraciones**. Sus "datos" son la telemetría: líneas de log y
spans. Este documento es el catálogo cerrado de lo que se puede registrar. Todo lo que no está
aquí se descarta (lista blanca, FR-009, SC-004).

## Reglas generales

- `outcome` solo existe en la línea de log y el span raíz (`ok` · `business_error` ·
  `unexpected_error`). Los spans de voz usan `voice.result`, `provider.result` y
  `voice.decision`, para que filtrar por un nombre nunca mezcle significados.

- **Prohibido** en cualquier campo: montos, saldos, descripciones, nombres de cuenta o
  categoría, email, contraseñas, tokens, cookies, transcripciones, prompts, URL con query,
  User-Agent completo y mensajes de excepciones que no son de dominio.
- Identificadores permitidos: `user_id` en logs (UUID interno, seudónimo; en spans solo hasta
  la 004, que lo retiró: specs/004-production-deploy/tasks.md T074), ids de recursos **solo**
  dentro de la plantilla de ruta (no se registran los valores), `ref` y `note_id`.
- Retención: 90 días (R9).

## 1. Referencia de operación (`ref`)

| Campo | Regla |
|---|---|
| Formato | `^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$` (base32 de Crockford, 8 caracteres + guion) |
| Origen | Cliente (`X-Request-ID`); si falta o es inválida, la genera el servidor |
| Aparece en | todas las líneas de log de la request, span raíz (`request.ref`), header `X-Request-ID`, `Problem.reference`, UI de error |

El regex actual del servidor (`[A-Za-z0-9._-]{1,64}`) sigue aceptando otros formatos de
herramientas externas. La UI solo muestra el formato corto.

## 2. Línea de log `request` (una por operación)

| Campo | Tipo | Ejemplo | Nota |
|---|---|---|---|
| `timestamp` | ISO-8601 UTC | `2026-12-06T20:04:11Z` | existente |
| `level` | `info` / `warning` / `error` | `warning` | según `outcome` |
| `event` | const | `request` | existente |
| `ref` | string | `7K3F-9QXA` | antes `request_id` (se renombra) |
| `user_id` | UUID \| ausente | `0193…` | ausente sin sesión |
| `operation` | string | `create_transfer` | `name` de la ruta FastAPI |
| `method` | string | `POST` | existente |
| `route` | string | `/api/v1/transfers` | plantilla, nunca la URL real |
| `status` | int | `422` | existente |
| `outcome` | enum | `ok` · `business_error` · `unexpected_error` | |
| `error_code` | string \| ausente | `account_archived` · `IntegrityError` | código de dominio o clase de excepción |
| `error_where` | string \| ausente | `finanzas.application.transfers:create:88` | en `business_error` y `unexpected_error` |
| `duration_ms` | float | `41.2` | existente |

Los 500 agregan una segunda línea `unhandled_exception` (`level=error`) con la traza de pila
saneada (R4): frames sí, mensaje solo con el nombre de la clase.

## 3. Span raíz (uno por request)

Nombre: `"{METHOD} {route}"` · Kind: `SERVER` · Estado: `ERROR` si `outcome != ok`.

| Atributo | = campo de log |
|---|---|
| `openinference.span.kind` | `CHAIN` |
| `request.ref` | `ref` |
| ~~`user.id`~~ | `user_id` (retirado de los spans en la 004 T074; el log lo conserva) |
| `operation` | `operation` |
| `http.request.method` | `method` |
| `http.route` | `route` |
| `http.response.status_code` | `status` |
| `outcome` | `outcome` |
| `error.code` | `error_code` |
| `error.type` | clase de excepción (5xx) |
| `error.where` | `error_where` |

Hijos: spans de base de datos y spans de voz.

### Span de base de datos (uno por consulta, listener propio, research.md › R3)

Nombre: operación SQL (`SELECT`, `INSERT`…) · Kind: `CLIENT` · Estado: `ERROR` sin descripción si
falla.

| Atributo | Valor |
|---|---|
| `db.system` | `sqlite` · `postgresql` |
| `db.operation` | primera palabra de la sentencia |
| `db.statement` | sentencia **parametrizada** (`?` / `%(name)s`), nunca los parámetros |
| `error.type` | clase de la excepción, si falla |

## 4. Spans de nota de voz

### `voice.draft` (hijo del raíz en `POST /voice-drafts`)

| Atributo | Tipo | Valores |
|---|---|---|
| `openinference.span.kind` | const | `CHAIN` |
| `voice.note_id` | string | `{trace_id}-{span_id}` (sin la firma que recibe el navegador) |
| `client.browser` | enum | `chrome` · `safari` · `firefox` · `edge` · `other` |
| `client.mobile` | bool | |
| `audio.mime` | string | MIME base (`audio/webm`) |
| `audio.bytes` | int | existente (`audio_bytes`) |
| `audio.duration_bucket` | enum | `0-3s` · `3-6s` · `6-10s` · `10-15s` |
| `context.accounts` | int | n.º de cuentas activas enviadas |
| `context.categories` | int | n.º de categorías enviadas |
| `transcript.words` | int | palabras de la transcripción (sin el texto) |
| `draft.kind` | enum | `expense` · `income` · `transfer` · `unsupported` · `multiple` |
| `draft.null_fields` | string[] | p. ej. `["amount","category"]` |
| `draft.account_resolved` | bool | cuenta (u origen y destino) a una existente |
| `draft.category_resolved` | bool | |
| `draft.notice_count` | int | existente (`notice_count`) |
| `voice.result` | enum | `draft` · `clarification` · `unsupported` · `silence` · `error` (antes `outcome`) |
| `error.code` | string | si `voice.result=error` |

### `voice.transcribe` (hijo de `voice.draft`)

| Atributo | Valor |
|---|---|
| `openinference.span.kind` | `LLM` |
| `llm.provider` | `openai` |
| `llm.model_name` | modelo configurado (snapshot fechado) |
| `prompt.version` | `STT_PROMPT_VERSION` |
| `llm.token_count.prompt` / `.completion` / `.total` | tokens |
| `llm.token_count.prompt_details.audio` | tokens de audio, si el proveedor los da |
| `audio.provider_ms` | duración que factura el proveedor (antes `audio_ms`), si la reporta |
| `provider.result` (`ok` · `empty` · `error`, antes `outcome`), `latency_ms`, `error.code` | |

### `voice.interpret` (hijo de `voice.draft`)

| Atributo | Valor |
|---|---|
| `openinference.span.kind` | `LLM` |
| `llm.provider` | `openai` / `ollama` |
| `llm.model_name` | `response.model` (snapshot que respondió) |
| `prompt.version` | `PROMPT_VERSION` |
| `schema.version` | `SCHEMA_VERSION` |
| `llm.token_count.prompt` / `.completion` / `.total` | tokens |
| `provider.result` (`ok` · `error`, antes `outcome`), `latency_ms`, `kind`, `error.code` | |
| `interpret.ambiguous_account` | `true` si el código vació una cuenta que el modelo eligió entre varias parecidas (US4) |

**Nunca**: `input.value`, `output.value`, `llm.input_messages`, `llm.output_messages`,
`llm.invocation_parameters` (incluiría el esquema con refs, que no es sensible pero sí
voluminoso).

### `voice.outcome` (raíz propia en `POST /voice-drafts/{note_id}/outcome`)

| Atributo | Tipo | Nota |
|---|---|---|
| `voice.note_id` | string | une con `voice.draft` |
| ~~`user.id`~~ | UUID | retirado en la 004 T074 |
| `voice.decision` | enum | `confirmed` · `discarded` |
| `corrected.count` | int | 0..7 |
| `corrected.kind` … `corrected.category` | bool | uno por campo de `CorrectableField` |
| link OTel | → `voice.draft` | |

## 5. Entidades de API (contrato)

### `CorrectableField` (enum cerrado)

`kind` · `account` · `to_account` · `amount` · `date` · `description` · `category`

`account` = cuenta del gasto/ingreso o el **origen** de la transferencia; `to_account` = destino.

### `VoiceDraftOutcome` (body de entrada)

| Campo | Tipo | Validación |
|---|---|---|
| `outcome` | `confirmed` \| `discarded` | requerido |
| `corrected_fields` | `CorrectableField[]` | sin repetidos, ≤ 7; debe estar vacío si `discarded` |

### `note_id` (path y respuesta)

`^[0-9a-f]{32}-[0-9a-f]{16}$`. Opaco para el cliente.

### `Problem.reference`

`string` opcional (presente en toda respuesta de error emitida por la app): la misma `ref`.

## 6. Estados del grabador (frontend)

```text
idle ──start──▶ recording ──stop (≥1 s, voz)──▶ sending ──▶ draft | error
                   │  ├─cancel─────────────────▶ idle            (no envía)
                   │  ├─stop (<1 s o silencio)─▶ no-voice ─▶ idle (no envía, "No escuché nada")
                   │  └─15 s──▶ limit-reached ─┬─Enviar────▶ sending
                   │                           └─Descartar─▶ idle (no envía)
                   └─error de micrófono──▶ error
```

Solo la transición a `sending` llama a la API y consume cuota.
