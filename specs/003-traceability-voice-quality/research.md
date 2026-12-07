# Research: Trazabilidad, depuración y calidad del registro

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Fecha**: 2026-12-06

Punto de partida (código de la 002):

- `infrastructure/logging.py`: `request_context_middleware` asigna `request_id` (uuid hex o el
  `X-Request-ID` entrante si es válido), lo liga a structlog y emite **una** línea `request`
  con método, ruta, estado y duración. No incluye usuario, operación, resultado ni código de
  error.
- `api/errors.py`: los handlers devuelven RFC 9457 sin referencia. Los 500 se loguean con
  `exc_info` completo, y el mensaje de la excepción puede llevar valores (p. ej.
  `IntegrityError` con parámetros).
- `infrastructure/tracing.py`: solo hay spans de voz (`voice.draft`, `voice.transcribe`,
  `voice.interpret`), con lista blanca `ALLOWED_ATTRIBUTES`. No hay span raíz por request, no
  se usan atributos OpenInference y Phoenix no puede calcular costo.
- Frontend: `ApiError` no conoce la referencia y `ProblemAlert` solo muestra el texto. Un fallo
  de red llega como `TypeError` de `fetch`.

## R1 — Código de referencia único de punta a punta (FR-001, FR-002, FR-006)

**Decisión**: el **cliente genera** la referencia de cada petición: 8 caracteres en base32 de
Crockford (40 bits, `crypto.getRandomValues`), mostrados como `XXXX-XXXX`. La envía en
`X-Request-ID`; el servidor ya acepta ese header si es válido y lo usa como `request_id`. Si
falta (curl, tests), el servidor genera uno con el mismo formato. Va en todos los logs, como
atributo `request.ref` del span raíz, en el header de respuesta y en un campo nuevo `reference`
del Problem.

**Rationale**: un mismo código cubre los tres casos. (1) Error del servidor: la referencia que
muestra el cliente es la del servidor. (2) Sin conexión: el cliente muestra la referencia que
*intentó* usar (FR-006) y, si el operador no la encuentra, confirma que no llegó. (3) Respuesta
perdida tras procesarse: la referencia sí aparece y el operador ve que se guardó. 8 caracteres
se dictan fácil y 40 bits bastan para un uso personal (probabilidad de colisión despreciable en
90 días).

**Alternativas**: uuid de 32 hex (imposible de dictar); el trace id de OTel (32 hex, mismo
problema, y no existe si el tracing está apagado); referencia solo del servidor (no cubre
FR-006).

## R2 — Una línea de log por operación con contexto completo (FR-003, FR-007, FR-008)

**Decisión**: ampliar la línea `request` de `request_context_middleware` con: `ref`,
`user_id` (ligado a contextvars en `get_current_session` al autenticar), `operation` (el
`name` de la ruta de FastAPI, p. ej. `create_transfer`), `route` (plantilla, p. ej.
`/api/v1/accounts/{account_id}`, nunca la URL con query), `outcome`
(`ok` / `business_error` / `unexpected_error`), `error_code` (código de dominio o tipo de
excepción), `status` y `duration_ms`. Los handlers de error dejan `error_code` y `outcome` en
`request.state`. Nivel: `info` para ok, `warning` para 4xx y `error` para 5xx.

**Rationale**: los logs son el respaldo cuando Phoenix no está (FR-008). `docker compose logs
backend | jq 'select(.ref=="7K3F-9QXA")'` o `select(.user_id==...)` resuelven SC-001 sin otra
herramienta. Usar la plantilla de ruta evita que ids o filtros de la query lleguen al log.

**Alternativas**: un log por capa (ruido y duplicados); loguear el body (prohibido, V).

## R3 — Trazas de todas las operaciones (FR-003, FR-005)

**Decisión**:

1. **Span raíz manual por request** en el mismo middleware (`SpanKind.SERVER`, nombre
   `"{METHOD} {route}"`), con los atributos de R2 y `user.id` (convención OpenInference, que
   Phoenix muestra por usuario). Pasa por la misma lista blanca que los spans de voz. El
   estado es `ERROR` en 5xx y en errores de negocio, para que se filtren fácilmente.
2. **Pasos de base de datos** con un listener propio de eventos de SQLAlchemy
   (`before/after_cursor_execute`, `handle_error`, ~40 líneas en `tracing.py`): un span por
   consulta con `db.system`, `db.operation` y la sentencia **parametrizada** (los valores
   van como parámetros ligados y no se leen). En error: estado ERROR **sin descripción** y
   `error.type` = clase de la excepción.
   *Cambio durante la implementación (2026-12-06)*: se descartó
   `opentelemetry-instrumentation-sqlalchemy`, porque su `_handle_error` copia
   `str(original_exception)` en el estado del span (un `IntegrityError` incluye los
   parámetros, es decir, montos) y porque `instrument()` es un singleton que solo instrumenta
   el primer engine. Además, el listener lee el proveedor activo en cada consulta, así que
   funciona igual con Phoenix y con el exportador de los tests.
3. **Pasos de proveedor**: los spans de voz existentes, que ahora quedan como hijos del span
   raíz.
4. **Dónde falló**: en el span raíz, `error.type` (clase de excepción) y `error.where`
   (`módulo:función:línea` del último frame del paquete `finanzas` en la traza de pila). **No**
   se usa `record_exception` (copiaría el mensaje, que puede llevar valores).

**Rationale**: sin instrumentación automática de FastAPI ni de OpenAI (la de OpenAI
capturaría prompts, como ya se descartó en la 002). La de SQLAlchemy da los pasos
lectura/escritura sin tocar los casos de uso, y el test de redacción (SC-004) verifica que no
se filtren valores.

**Alternativas**: un port `Tracer` con spans manuales en cada caso de uso (más código en todas
las capas, mismo resultado); `opentelemetry-instrumentation-fastapi` (captura la URL completa
con query y headers configurables; el span manual es más corto y controlado).

## R4 — Errores inesperados sin filtrar datos (FR-004, SC-004)

**Decisión**: nuevo procesador de structlog `safe_exc_info`, previo a `format_exc_info`. Para
excepciones que no son `DomainError`, reemplaza el mensaje por el nombre de la clase y conserva
los frames (archivo, línea y función, sin variables locales). Los `DomainError` ya tienen
mensajes fijos sin datos. El 500 que ve el usuario sigue siendo genérico, con `reference`.

**Rationale**: la traza de pila muestra el paso exacto; el mensaje es lo que puede llevar
valores (`IntegrityError`, `ValueError(f"...{amount}")`).

## R5 — Atributos OpenInference y costo en Phoenix (FR-011)

**Decisión**: los spans de proveedor usan las convenciones OpenInference que Phoenix necesita
para calcular costo: `openinference.span.kind = "LLM"`, `llm.provider`, `llm.model_name`,
`llm.token_count.prompt`, `llm.token_count.completion` y `llm.token_count.total` como atributos
de primer nivel. En STT se agregan además los tokens de audio
(`llm.token_count.prompt_details.audio`). El span raíz usa `openinference.span.kind = "CHAIN"`
y el de borrador también. Nunca se usan `input.value`, `output.value` ni `llm.input_messages`
(llevarían la transcripción).

Phoenix calcula el costo desde tokens y modelo y lo suma por traza y proyecto. Si un modelo no
está en su tabla de precios, se agrega en *Settings › Models* con un patrón de nombre
(quickstart).

**Fuentes**: [Phoenix cost tracking](https://www.arize.com/docs/phoenix/tracing/how-to-tracing/cost-tracking).

## R6 — Versionado de lo que produce un borrador (FR-011, FR-013)

**Decisión**:

- **Modelo**: `llm.model_name` toma el modelo que **devuelve** la respuesta del LLM
  (`response.model`, con la fecha del snapshot). En STT, la respuesta no trae el modelo, así
  que se usa el configurado. Los defaults de `config.py` se fijan a snapshots fechados cuando
  el proveedor los ofrece.
- **Instrucciones y esquema**: constantes `PROMPT_VERSION` y `SCHEMA_VERSION` (p. ej.
  `"2026-12-06.1"`) en el módulo del intérprete, y `STT_PROMPT_VERSION` en el de STT. Un test
  guarda el hash de `SYSTEM_PROMPT` / `_PROMPT_BASE` / esquema y falla si cambian sin cambiar
  la versión.
- **Contexto de la nota** (en `voice.draft`): `client.browser` (chrome/safari/firefox/edge/
  other, derivado del User-Agent), `client.mobile` (bool), `audio.mime`, `audio.duration_bucket`
  (`0-3s`, `3-6s`, `6-10s`, `10-15s`), `context.accounts`, `context.categories`,
  `transcript.words`, `draft.null_fields` (lista de nombres), `draft.account_resolved`,
  `draft.category_resolved`, `draft.notice_count`, `draft.kind` y `outcome`.

**Rationale**: así se agrupa la tasa de corrección por versión (FR-013) y se distingue un
cambio silencioso del proveedor de uno propio. Del User-Agent solo queda la familia (el UA
completo ayuda a identificar el dispositivo).

## R7 — Resultado del borrador: confirmado / descartado y campos corregidos (FR-012)

**Decisión**:

- `POST /voice-drafts` devuelve un `note_id` = `{trace_id}-{span_id}` (32 + 1 + 16 hex) del
  span `voice.draft`, o uno aleatorio con el mismo formato si el tracing está apagado.
- Nuevo `POST /voice-drafts/{note_id}/outcome` con body `{ outcome: "confirmed" | "discarded",
  corrected_fields: [...] }`, que responde 204. El frontend lo llama **después** de que
  `POST /transactions` o `/transfers` responde ok, o al tocar Descartar. Lo hace sin bloquear
  la UI: ante error de red o 5xx se reintenta una vez; si vuelve a fallar no se muestra error (es telemetría; SC-006 ≥ 95 %).
- El backend no persiste nada. Emite un span `voice.outcome` con `voice.note_id`, `user.id`,
  `outcome`, `corrected.count` y un booleano `corrected.<campo>` por cada campo (`kind`,
  `account`, `to_account`, `amount`, `date`, `description`, `category`). También deja una
  línea de log `voice_outcome`. El span lleva un **link** OTel al span de la nota (decodificado del
  `note_id`) para saltar de uno a otro en Phoenix.
- Los campos corregidos los **calcula el cliente**, que tiene el borrador y el formulario
  final. Es una enumeración cerrada y el servidor rechaza nombres desconocidos (422).
- Si la confirmación ocurre sin `note_id` (recarga u otra sesión), el cliente no envía nada:
  el caso límite "confirmación tras perder el enlace" queda sin métrica, en vez de con una
  métrica falsa.

**Rationale**: no cambia el contrato de 001 (`POST /transactions` / `/transfers`), no
persiste estado y no acopla el backend a la API de Phoenix. Un usuario que falsifique el body
solo distorsiona sus propias métricas; se acepta y queda documentado.

**Alternativas**: agregar `voice_note_id` a `POST /transactions` (toca el contrato 001 y el
dominio por telemetría); escribir anotaciones en Phoenix desde el backend (acopla la app a
Phoenix en tiempo de ejecución; se hace en el script de R8).

## R8 — Tasa de corrección y deriva (FR-013, FR-014)

**Decisión**: script `backend/evals/voice/drift_report.py`, fuera de CI como `run_eval.py`.

1. Lee de Phoenix los spans `voice.draft` y `voice.outcome` de un periodo (cliente
   `arize-phoenix-client`).
2. Los une por `voice.note_id`.
3. Imprime la tasa de corrección por campo y la tasa de descarte, agrupadas por
   `llm.model_name` + `prompt.version` (y por STT).
4. Con `--annotate`, escribe en Phoenix una anotación `correction` (score = n.º de campos
   corregidos, label confirmed/discarded) sobre cada span de nota, para verla en la UI.

El procedimiento para repetir la evaluación ante alarma va en `evals/voice/README.md`: cuándo
correrla (tasa de un campo > 2× la del periodo anterior, reporte de usuario, cambio de modelo)
y cómo compararla con `results/` anteriores.

**Rationale**: la consulta y las anotaciones quedan en una herramienta del operador, no en la
app. Nada de esto corre periódicamente (FR-014: solo ante alarma).

**Dependencia nueva**: `arize-phoenix-client` (solo grupo dev, ligero, sin el servidor).

## R9 — Retención de 90 días (FR-010)

**Decisión**:

- **Phoenix**: `PHOENIX_DEFAULT_RETENTION_POLICY_DAYS=90` en `docker-compose.yml`. Phoenix
  borra las trazas más antiguas en su limpieza semanal, así que en la práctica duran entre 90 y
  ~97 días. Además, la imagen se fija a una versión en lugar de `latest`.
- **Logs de Docker**: el driver de logs no tiene retención por tiempo. Se usa el driver `local`
  con `max-size: 20m` y `max-file: 10`: con el tráfico personal estimado (< 1 MB/día) eso da
  bastante más de 90 días, así que el límite real lo pone el tamaño. Se documenta como
  aproximación local; en la nube (ADR 0004) se configura un sink con 90 días exactos.

**Fuentes**: [Phoenix data retention](https://arize.com/docs/phoenix/settings/data-retention).

**Riesgo aceptado**: en local, los logs pueden durar más de 90 días si el volumen es bajo. Para
cumplir exacto en local habría que montar un rotador externo (cron); no se justifica para un
entorno de desarrollo.

## R10 — Interpretación: transferencia a terceros y nombres parecidos (FR-015, FR-016, FR-017)

**Decisión**: solo cambian las instrucciones (`PROMPT_VERSION` sube), con reglas genéricas:

- "Transferí/pasé/envié/mandé X a [destino]": si el destino es una cuenta del contexto, es
  transferencia. Si es una persona, comercio o concepto, es **gasto** en la cuenta de origen y
  la descripción es el destino. Solo se usa `unknown` cuando la nota habla explícitamente de una
  cuenta propia que no está ("a mi cuenta de Davivienda").
- Nombres parecidos: si una palabra de la transcripción se parece en sonido o escritura al
  nombre de **una** cuenta del contexto ("Nube"/"nú" → "Nu", "Davis" → "Davi") y el contexto de
  la frase indica una cuenta ("con la", "desde", "a la"), se elige esa cuenta. Si se parece a
  varias, se usa null (el borrador pide aclaración). Sin parecido no hay cuenta. El enum del
  esquema sigue impidiendo inventar cuentas (SC-006 de la 002).
- `cases.yaml` suma ≥ 5 casos de cada tipo, incluido uno con dos candidatas y uno de otro
  usuario con otro nombre (prueba de que la regla es genérica).

**Rationale**: el LLM ya recibe la lista de cuentas; la regla de parecido no necesita tablas
por nombre. Un matcher difuso determinista en el dominio (Levenshtein/fonético) sería más
código y fallaría con fonética del español ("Nu" vs "Nube" tiene distancia 2). Si la
evaluación muestra que el prompt no basta, se reconsidera.

## R11 — Grabación: Cancelar, silencio, < 1 s y límite de 15 s (FR-018..020)

**Decisión** (solo frontend, en `useRecorder`):

- **Cancelar**: detiene el `MediaRecorder` con `onstop` anulado, libera el micrófono y no
  llama al callback.
- **Silencio**: un `AnalyserNode` de Web Audio sobre el mismo stream mide el RMS cada ~50 ms y
  guarda el máximo. Si al terminar `maxRms < VOICE_SILENCE_RMS` (configurable, valor inicial
  0,02, calibrado con las notas reales de la 002) o la duración es < 1000 ms, se descarta y se
  muestra "No escuché nada". Si el navegador no tiene `AudioContext`, se omite la medición y se
  envía.
- **Límite**: al llegar a 15 s, nuevo estado `limit-reached` que guarda `{audio, durationMs}`
  en memoria y muestra "Llegaste al límite de 15 s" con **Enviar** y **Descartar**. Nada se
  envía hasta que el usuario elige.
- La traza no cambia (lo descartado nunca llega al servidor, SC-008).

**Rationale**: costo 0 y sin dependencias. Vitest simula `AudioContext` y `MediaRecorder`.

## R12 — Migración del modelo de transcripción (FR-021)

**Decisión**: en la implementación, revisar la página de deprecaciones del proveedor (la fecha
2027-02-26 de la 002 está sin confirmar) y elegir el sucesor que recomiende con snapshot
fechado. Correr la evaluación con las notas reales de la 002 y comparar con
`results/2026-12-06-2.md`. Si la calidad no empeora y el costo es < USD 0,003 por nota, se
cambia el default en `config.py`, `.env.example` y el ADR/research correspondiente, con su
nuevo `llm.model_name` visible en las trazas.

**Rationale**: es un cambio de configuración. La adaptación por posibles diferencias de API
queda en el adapter `openai_stt.py`, ya aislado por el port.

## R13 — Frontend: mostrar la referencia

**Decisión**:

- `api/client.ts`: el middleware genera la referencia por request y la pone en
  `X-Request-ID`. `ApiError` gana `reference` y `occurredAt`.
- Nuevo `NetworkError(reference, occurredAt)` para fallos de `fetch` (envuelto en `unwrap`).
- `ProblemAlert` recibe opcionalmente el error y muestra debajo del mensaje: "Código: 7K3F-9QXA
  · 3:04 p. m.". Para un `NetworkError`, el mensaje es "No se pudo conectar con el servidor; es
  posible que la operación no se haya guardado".
- El código se puede seleccionar y copiar (texto plano, sin botón extra).
- Todas las pantallas que usan `ProblemAlert` pasan el error.

**Rationale**: un solo punto (client + ProblemAlert) cubre el 100 % de los errores (SC-002)
sin tocar cada formulario.

## Dependencias nuevas

| Dependencia | Grupo | Por qué |
|---|---|---|
| `arize-phoenix-client` | dev | Script de deriva y anotaciones (R8); no corre en la app ni en CI. |

Frontend: ninguna (Web Audio y `crypto` son nativos).
