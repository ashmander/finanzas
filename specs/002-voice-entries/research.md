# Research: Registro de Movimientos por Voz

Cada decisión resuelve una incógnita del Technical Context de [plan.md](./plan.md).

## R1. Flujo general: borrador sin persistencia

- **Decision**: `POST /api/v1/voice-drafts` recibe el audio, transcribe, interpreta y devuelve un
  borrador. **No se persiste** ni el audio, ni la transcripción, ni el borrador. Al confirmar, el
  frontend llama a los endpoints existentes `POST /transactions` o `POST /transfers`, que aplican
  todas las reglas de la feature 001 (FR-008).
- **Rationale**: cero estado nuevo de dominio; reutiliza validaciones y la inmutabilidad ya
  probadas; el borrador editable vive solo en el cliente (spec: "si cierra la pantalla se pierde").
- **Alternatives**: guardar borradores en DB con endpoint `/confirm` (más estado, retención de
  datos sensibles, YAGNI); crear el movimiento automáticamente (descartado por la spec).

## R2. Ports y adapters

- **Decision**: dos ports en `domain/ports.py`:
  - `SpeechToText.transcribe(audio: bytes, mime_type: str, hints: Sequence[str]) -> str`
  - `EntryInterpreter.interpret(transcript: str, context: InterpretationContext) -> Interpretation`

  Adapters en `infrastructure/ai/`:
  - `OpenAISpeechToText` y `OpenAICompatibleInterpreter` (SDK `openai`, `base_url` configurable:
    sirve para OpenAI y para Ollama/otros proveedores compatibles sin código extra).
  - Fakes deterministas en `tests/fakes.py` para tests (FR-020).

  Selección por configuración: `FINANZAS_STT_PROVIDER`, `FINANZAS_LLM_PROVIDER` (`openai` |
  `disabled`); `FINANZAS_LLM_BASE_URL` opcional apunta a Ollama.
- **Rationale**: constitución III (infra inyectada por interfaces) y FR-014. Un solo adapter
  compatible OpenAI cubre los dos proveedores que hoy importan; Claude u otro SDK se agrega como
  adapter nuevo cuando haga falta (VIII, YAGNI).
- **Alternatives**: LangChain/LiteLLM (dependencia pesada para dos llamadas); un adapter por
  proveedor desde ya (YAGNI).

## R3. Transcripción

- **Decision**: `gpt-4o-mini-transcribe`, `language="es"`, con `prompt` que incluye los nombres
  de las cuentas activas y categorías del usuario (mejora el reconocimiento de "Nu", "Rappi",
  "Bancolombia"). Formatos aceptados: `audio/webm` (Chrome/Firefox, opus), `audio/mp4` (Safari),
  `audio/ogg`, `audio/wav`, `audio/mpeg`.
- **Rationale**: ~USD 0,003/min; español sólido; los nombres de cuenta ya se envían al intérprete
  (FR-012), enviarlos como pista no amplía los datos compartidos.
- **Alternatives**: `whisper-1`/`gpt-4o-transcribe` (2× costo); faster-whisper local (sin costo,
  pero CPU y peor con ruido; queda posible vía port).
- **Riesgo confirmado (verificado 2026-12-06, spec 003 T048)**: la página oficial de
  [deprecations de OpenAI](https://developers.openai.com/api/docs/deprecations) lista
  `gpt-4o-mini-transcribe` y su snapshot `gpt-4o-mini-transcribe-2025-12-15` como obsoletos
  (aviso del 2026-08-26) con retiro el **2027-02-26**. Sucesores recomendados:
  **`gpt-transcribe`** (por archivo, el que aplica aquí) o `gpt-live-transcribe` (tiempo
  real). El snapshot `-2025-03-20` se retira antes, el 2027-01-20. Al retirarse, la voz respondería 502
  (`voice_provider_error`); el registro manual no se afecta. **Antes de febrero de 2027**:
  1. Confirmar fecha y sucesor en la documentación oficial.
  2. Verificar que el sucesor acepta la misma llamada (`audio.transcriptions`, `language`,
     `prompt` con nombres de cuentas) y su precio por minuto (SC-007: < USD 0,003 por nota).
  3. Cambiar `FINANZAS_STT_MODEL` (sin cambio de código si el punto 2 se cumple) y repetir la
     medición de T050 con algunas notas reales.
  La 002 se cierra con `gpt-4o-mini-transcribe` (validado con T049/T050). Va en la 003 o en un
  cambio pequeño aparte.

## R4. Interpretación con salida estructurada

- **Decision**: Chat Completions con **structured outputs** (`response_format` JSON Schema
  `strict`), modelo *mini* configurable (`FINANZAS_LLM_MODEL`, por defecto el mini vigente de
  OpenAI; verificar nombre y precio al implementar). El schema es un objeto único:
  `kind ∈ {expense, income, transfer, unsupported, multiple}`, `account_ref`, `from_account_ref`,
  `to_account_ref`, `category_ref` (todos **enum de refs cortas** `a1..aN`/`c1..cN` o `null`),
  `amount` (string decimal o `null`), `date` (ISO `YYYY-MM-DD` o `null`), `description`
  (string ≤ 140 o `null`). `temperature` baja / default del modelo.
- **Rationale**: un schema estricto garantiza JSON válido; las referencias por enum impiden que
  el modelo invente cuentas o categorías (SC-006); refs cortas en vez de UUIDs reducen tokens y no
  exponen IDs internos. `null` = dato faltante → el dominio lo marca (FR-007).
- **Alternatives**: tool calling con 3 herramientas (equivalente, más tokens y más ramas); JSON
  libre (requiere reintentos).

## R5. Resolución y validación del borrador (dominio)

- **Decision**: función pura `build_draft(interpretation, context) -> VoiceDraft` en
  `domain/voice.py`: traduce refs a IDs reales, parsea el monto con `Money` en la moneda de la
  cuenta (inválido o con decimales no admitidos → faltante), valida fecha (futura → aviso
  `future_date`), transferencia con monedas distintas → aviso `currency_mismatch` sin cuentas
  propuestas, una sola cuenta activa y sin mención → se propone esa cuenta (spec US3-4),
  `missing_fields` y `notices`. Normalizaciones coloquiales ("50 lucas", "2 palos") las hace el
  LLM; el dominio solo acepta el string decimal resultante.
- **Rationale**: reglas deterministas testeables al 90 % de cobertura sin red (constitución II).
- **Alternatives**: confiar en el LLM para todo (no verificable, rompe SC-006).

## R6. Límites: duración, tamaño, frecuencia

- **Decision**:
  - **Duración**: el cliente corta la grabación a 15 s y envía `duration_ms`; el servidor
    rechaza `duration_ms > 15500` (422 `audio_too_long`).
  - **Tamaño**: `≤ 512 KB` verificado mientras se lee el upload: se corta al pasar el tope y
    se rechaza (413) **antes** de llamar al proveedor. 15 s legítimos pesan ~60–240 KB (opus a
    32 kbps en Chrome/Firefox; aac con bitrate mayor en Safari). Es la defensa real del servidor:
    un cliente que mienta en `duration_ms` queda acotado a ~2 min de voz por nota
    (≈ USD 0,006) y a la cuota diaria.
  - **Grabación**: la app corta sola a los 15 s con cuenta regresiva (no se graba libre y se
    descarta después: misma economía, peor experiencia).
  - **Por minuto**: 3 por usuario, limitador en memoria (generalizar `LoginRateLimiter` a
    `FixedWindowRateLimiter`), cuenta todos los intentos.
  - **Diario**: 20 por usuario y **día local del usuario**, persistido en tabla
    `voice_note_usage`; se incrementa cuando la nota llegó al proveedor y se procesó (borrador, aclaración o
    ininteligible); no en validaciones previas (413/422 de formato) ni en errores del
    sistema/proveedor (502/503) (FR-015).
- **Rationale**: el servidor no puede medir la duración sin decodificar el audio (ffmpeg = dep
  pesada); `duration_ms` declarado + tope de tamaño + cuota diaria acotan el costo aun si un
  cliente miente. La cuota diaria debe sobrevivir reinicios → DB.
- **Alternatives**: decodificar con ffmpeg/pyav (dependencia nativa); cuota diaria en memoria
  (se reinicia con el proceso).
- **Riesgo aceptado**: dos notas concurrentes en el límite pueden pasar a 21; irrelevante para
  costo.

## R7. Privacidad y seguridad

- **Decision**:
  - Audio en memoria (`bytes`), nunca en disco ni DB; se descarta al terminar la request.
  - Agregar `transcript`, `text`, `prompt`, `account_name` a `SENSITIVE_KEYS` del logger.
  - Errores del proveedor se mapean a `VoiceProviderError` con código genérico; el mensaje
    original del proveedor no se loguea completo ni se devuelve (puede contener texto).
  - Al LLM: transcripción + cuentas activas (ref, nombre, moneda) + categorías (ref, nombre,
    tipo) + fecha de hoy. Sin email, saldos ni historial (FR-012).
  - Prompt injection (FR-018): system prompt fijo declara la transcripción como dato; la
    transcripción va en el mensaje de usuario entre delimitadores; la salida está restringida por
    schema y enums; el resultado nunca ejecuta nada (solo borrador).
  - Claves: `FINANZAS_OPENAI_API_KEY`, distintas por entorno; nunca en repo.
- **Rationale**: constitución V, ADR 0005.

## R8. Observabilidad (Phoenix)

- **Decision**: spans OpenTelemetry **manuales** (`voice.transcribe`, `voice.interpret`,
  `voice.draft`) con atributos permitidos por lista blanca: `provider`, `model`, `latency_ms`,
  `input_tokens`, `output_tokens`, `audio_ms`, `kind`, `outcome`
  (`draft`/`clarification`/`unsupported`/`error`), `missing_count`. Exportador OTLP HTTP a
  Phoenix si `FINANZAS_OTEL_ENDPOINT` está definido; si no, no-op. **Sin auto-instrumentación**
  (capturaría prompts y respuestas). Phoenix corre local vía Docker.
- **Rationale**: FR-013, SC-005; `opentelemetry-sdk` y el exportador OTLP HTTP ya están en el
  lockfile como dependencias transitivas — se declaran explícitas.
- **Alternatives**: `openinference-instrumentation-openai` con `hide_inputs/outputs` (más deps,
  riesgo de fuga si se cambia una variable); Arize SDK propietario.

## R9. Frontend: grabación

- **Decision**: `MediaRecorder` con el primer MIME soportado de
  `audio/webm;codecs=opus` → `audio/mp4` → `audio/ogg`; `audioBitsPerSecond: 32000`; corte
  automático a 15 s con cuenta regresiva; envío `multipart/form-data` (`audio`, `duration_ms`)
  con el wrapper existente (CSRF). Borrador editable reutiliza los campos y hooks de
  `features/transactions` y `features/transfers`; confirmar llama sus mutaciones.
- **Rationale**: API nativa en navegadores modernos; 32 kbps opus es de sobra para voz y
  mantiene el archivo < 100 KB.
- **Alternatives**: librerías de grabación (innecesarias); Web Speech API del navegador
  (soporte desigual, envía audio a terceros sin control).

## R10. Evaluación de precisión (FR-019)

- **Decision**: `backend/evals/voice/cases.yaml` (30 frases con contexto de cuentas/categorías
  ficticias y resultado esperado) + `backend/evals/voice/run_eval.py` que llama al
  `EntryInterpreter` real **desde texto** y escribe un reporte en
  `backend/evals/voice/results/<fecha>.md`. Se ejecuta manualmente **una sola vez**; no corre en
  CI ni en `pytest`. Se repite solo ante mal funcionamiento o cambio de proveedor/modelo.
  Costo estimado < USD 0,05 por corrida.
- **Rationale**: decisión explícita del usuario; costo y no-determinismo fuera de CI
  (constitución II).
- **Alternatives**: eval en CI (costo recurrente, no determinista).

## R11. Errores HTTP nuevos

| Situación | Status | `code` |
|---|---|---|
| Audio > 512 KB | 413 | `audio_too_large` |
| `duration_ms` > 15,5 s, audio vacío, MIME no soportado | 422 | `audio_too_long` / `audio_empty` / `audio_unsupported` |
| No se entendió nada (transcripción vacía) | 422 | `audio_unintelligible` |
| Límite por minuto | 429 + `Retry-After` | `rate_limited` |
| Cuota diaria agotada | 429 + `Retry-After` (hasta medianoche local) | `daily_quota_exceeded` |
| Proveedor caído / timeout / sin saldo | 502 | `voice_provider_error` |
| Proveedor deshabilitado por config | 503 | `voice_disabled` |
| Usuario sin cuentas activas | 409 | `no_active_accounts` |

Timeouts: 10 s por llamada al proveedor, sin reintentos automáticos más allá de 1 (SC-002).
