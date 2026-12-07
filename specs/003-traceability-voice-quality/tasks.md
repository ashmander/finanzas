---

description: "Task list for feature 003-traceability-voice-quality"
---

# Tasks: Trazabilidad, depuración y calidad del registro

**Input**: Design documents from `/specs/003-traceability-voice-quality/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/openapi.yaml, quickstart.md

**Tests**: INCLUIDOS y obligatorios. La constitución (Principio II, Test-First) exige escribir
cada test y verlo fallar antes de implementar. Los spans se verifican con un exportador en
memoria y la generación de referencias con aleatoriedad inyectada: sin red y sin costo. Las
evaluaciones con el proveedor real (T043, T049) **no** son tests: se corren a mano, solo
cuando corresponde (FR-014).

**Organization**: tareas agrupadas por historia de usuario; cada historia se puede probar por
separado.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1 diagnosticar operación reportada, US2 trazar nota de voz, US3 deriva,
  US4 interpretación, US5 grabador, US6 migración STT
- Paths: `backend/src/finanzas/`, `backend/tests/`, `backend/evals/`, `frontend/src/`, `frontend/tests/`
- Citas `data-model.md › Entity.field` remiten a la restricción canónica; no se duplican aquí.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: dependencias e infraestructura local (plan.md › Technical Context, research.md › R9)

- [X] T001 Agregar dependencias con `uv add` en backend/pyproject.toml: grupo dev `arize-phoenix-client` (research.md › Dependencias nuevas; la instrumentación SQLAlchemy se descartó, ver research.md › R3)
- [X] T002 [P] En docker-compose.yml: fijar la imagen de Phoenix a una versión concreta (no `latest`), agregar `PHOENIX_DEFAULT_RETENTION_POLICY_DAYS: "90"` y, en el servicio `backend`, `logging: { driver: local, options: { max-size: 20m, max-file: "10" } }` (research.md › R9)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: referencia de operación, catálogo de atributos y span raíz que usan todas las
historias. **Bloquea** US1–US3.

### Tests primero (deben fallar)

- [X] T003 [P] Test unitario del generador de referencias en backend/tests/unit/infrastructure/test_request_ref.py: formato data-model.md › Referencia de operación.Formato; el servidor conserva un `X-Request-ID` entrante válido (regex actual) y genera uno corto si falta o es inválido; generador con `random` inyectado (determinista)
- [X] T004 [P] Test unitario de la lista blanca en backend/tests/unit/infrastructure/test_tracing_attributes.py: se aceptan exactamente los atributos de data-model.md › 3. Span raíz y › 4. Spans de nota de voz; se descartan `input.value`, `output.value`, `llm.input_messages`, `llm.output_messages`, `llm.invocation_parameters` y cualquier nombre no listado; los valores `None` no se escriben
- [X] T005 [P] Test unitario de `browser_family(user_agent)` en backend/tests/unit/infrastructure/test_tracing_attributes.py: Chrome, Safari (iOS y macOS), Firefox, Edge, desconocido → valores de data-model.md › voice.draft.client.browser; `client.mobile` correcto; el UA completo nunca se devuelve

### Implementación

- [X] T006 Implementar `new_request_ref(rand)` y su uso en `request_context_middleware` en backend/src/finanzas/infrastructure/logging.py: contextvar `ref` (renombra `request_id`, data-model.md › 2. Línea de log.ref) y header `X-Request-ID` de respuesta con la misma ref (research.md › R1). Guardar además la ref en `request.state.ref`, que sobrevive fuera del middleware (lo usa T009). Actualizar todos los usos de `request_id` (`grep -rn request_id backend frontend`), incluidos backend/tests/integration/test_log_redaction.py y los tests de plataforma
- [X] T007 Ampliar backend/src/finanzas/infrastructure/tracing.py:
  - `ALLOWED_ATTRIBUTES` = catálogo de data-model.md §3–§4, renombrando `audio_bytes` → `audio.bytes`, `notice_count` → `draft.notice_count`, `error_code` → `error.code`, `outcome` → `voice.result` / `provider.result` / `voice.decision` según el span (data-model.md › Reglas generales), `audio_ms` → `audio.provider_ms` en `voice.transcribe` (data-model.md › voice.transcribe.audio.provider_ms), para que no se pierda ningún atributo existente;
  - helper genérico `span(name, kind, **attrs)` que reemplaza `voice_span`, manteniendo el wrapper que filtra;
  - `browser_family()`, `duration_bucket(ms)` (data-model.md › voice.draft.audio.duration_bucket) y `current_note_id()` (data-model.md › 5. note_id).
  - Actualizar los llamadores existentes (application/voice.py, api/routes/voice.py, infrastructure/ai/*.py) sin cambiar su comportamiento.
- [X] T008 Crear `instrument_engine(engine)` en backend/src/finanzas/infrastructure/tracing.py: registra listeners de SQLAlchemy (`before_cursor_execute`/`after_cursor_execute`/`handle_error`) que crean un span por consulta con el proveedor **activo en ese momento**, sea el de Phoenix (`setup_tracing`) o el de los tests (`use_provider`); sin proveedor no hacen nada. Atributos: `db.system`, `db.operation`, `db.statement` (parametrizada). En error, estado ERROR sin descripción y `error.type`. Llamarlo desde `create_app` en backend/src/finanzas/main.py (research.md › R3)
- [X] T009 Agregar `reference: str | None` a `Problem` en backend/src/finanzas/api/schemas.py y rellenarlo en `problem_response` de backend/src/finanzas/api/errors.py con `request.state.ref` (data-model.md › 5. Problem.reference). `problem_response` pone además el header `X-Request-ID` con la misma ref, así el 500 (respondido por `ServerErrorMiddleware`, fuera del middleware de contexto) también lo trae. Incluye el 413 del middleware de backend/src/finanzas/main.py
- [X] T010 Regenerar el cliente TS (`pnpm gen:api`) en frontend/src/api/schema.d.ts con el delta de contracts/openapi.yaml, y agregar los casos de contrato 003 en backend/tests/contract/test_openapi_contract.py (Problem.reference, header X-Request-ID, VoiceDraftResult.note_id, POST /voice-drafts/{note_id}/outcome)

**Checkpoint**: todas las respuestas de error traen `reference`; los tests T003–T005 pasan.

---

## Phase 3: User Story 1 - Encontrar y diagnosticar una operación reportada (Priority: P1) 🎯 MVP

**Goal**: con el código que ve el usuario, o con usuario + hora + operación, el operador
encuentra la operación en los logs y en Phoenix y ve qué falló, sin datos sensibles.

**Independent Test**: quickstart.md › Escenarios 1–4: transferencia a una cuenta archivada →
código visible → `jq` por `ref` y filtro en Phoenix muestran `create_transfer`,
`business_error` y `account_archived`.

### Tests primero (deben fallar)

- [X] T011 [P] [US1] Test de integración en backend/tests/integration/test_request_tracing.py (exportador en memoria + `caplog`/structlog capture):
  - éxito, error de negocio (`account_archived`), validación (422), no autenticado (401) y 500 forzado;
  - cada caso genera **una** línea `request` con todos los campos de data-model.md › 2. Línea de log (`operation` = nombre de la ruta, `route` = plantilla, sin query) y **un** span raíz con los atributos de data-model.md › 3. Span raíz;
  - estado del span ERROR si `outcome != ok`;
  - spans hijos de SQLAlchemy presentes;
  - en el 500, la línea `request` existe, la respuesta trae `X-Request-ID` y `Problem.reference`, y el span raíz tiene `error.type`/`error.where`;
  - en el error de negocio, `error.where` apunta a la función que lanzó el `DomainError` (M1);
  - con un exportador que lanza excepción, la respuesta sale igual y la línea de log existe (FR-008).
- [X] T012 [P] [US1] Test de redacción de **todas** las operaciones en backend/tests/integration/test_redaction_all.py:
  - recorre registro, login fallido y exitoso, cuentas, categorías, movimientos, transferencias, anulaciones, resumen y voz (con fakes);
  - usa datos centinela (monto `987654.32`, descripción `CENTINELA-DESC`, cuenta `CENTINELA-CTA`, email `centinela@example.com`);
  - verifica que ningún centinela aparece en logs ni en ningún atributo, evento o nombre de span, incluidas las sentencias SQL (SC-004);
  - reutiliza los helpers de backend/tests/integration/test_log_redaction.py.
- [X] T013 [P] [US1] Test de `safe_exc_info` en backend/tests/unit/infrastructure/test_logging.py: una excepción no de dominio con un valor en su mensaje (`ValueError("monto 987654.32")`) se registra con clase, frames y `error_where` (data-model.md › 2. Línea de log.error_where) pero sin el mensaje; un `DomainError` conserva su mensaje fijo
- [X] T014 [P] [US1] Test unitario en frontend/tests/unit/client.test.ts:
  - cada request lleva `X-Request-ID` con el formato corto;
  - `ApiError` expone `reference` (del header o del Problem) y `occurredAt`;
  - un fallo de `fetch` se convierte en `NetworkError` con la ref que se intentó usar;
  - `shouldRetry` sigue reintentando `NetworkError`.
- [X] T015 [P] [US1] Test de componente en frontend/tests/unit/problemAlert.test.tsx:
  - con `ApiError`, muestra mensaje + `Código: XXXX-XXXX · <hora local>`;
  - con `NetworkError`, muestra el mensaje de "no se pudo conectar" + código;
  - sin error no renderiza nada;
  - el código es texto seleccionable dentro del `role="alert"`;
  - determinista: zona horaria fija (`TZ=America/Bogota` en el setup de Vitest) y `occurredAt` fijo; no se usa el reloj real.
- [X] T016 [P] [US1] Test E2E en frontend/tests/e2e/errors.spec.ts: transferencia rechazada (API simulada con 422 + `reference`) muestra el código; red caída muestra el mensaje de conexión con código

### Implementación

- [X] T017 [US1] En backend/src/finanzas/api/deps.py, `get_current_session` liga `user_id` a los contextvars de structlog y lo guarda en `request.state` tras autenticar (research.md › R2)
- [X] T018 [US1] En backend/src/finanzas/api/errors.py, cada handler guarda en `request.state` `outcome` y `error_code`:
  - `business_error` + `exc.code` en dominio, validación, CSRF y rate limit, más `error_where` (último frame de `finanzas.*` de la traza del `DomainError`) para ver en qué paso falló (data-model.md › 2. Línea de log.error_where);
  - `unexpected_error` + nombre de la clase y `error_where` en `Exception`.
  - El handler de 500 deja de pasar el mensaje original.
- [X] T019 [US1] Implementar el procesador `safe_exc_info` en backend/src/finanzas/infrastructure/logging.py, antes de `format_exc_info` (research.md › R4)
- [X] T020 [US1] Ampliar `request_context_middleware` en backend/src/finanzas/infrastructure/logging.py y backend/src/finanzas/infrastructure/tracing.py:
  - abre el span raíz `"{METHOD} {route}"` (kind SERVER, `openinference.span.kind=CHAIN`) antes de `call_next` para que los spans de DB y voz queden como hijos;
  - al terminar, toma `operation`/`route` del `request.scope["route"]`, y `user_id`/`outcome`/`error_code` de `request.state`;
  - escribe los atributos de data-model.md › 3. Span raíz y la línea de log de data-model.md › 2. Línea de log, con nivel según `outcome`;
  - **errores 500**: el handler de `Exception` corre en `ServerErrorMiddleware`, fuera de este middleware, así que `call_next` lanza la excepción. Envolver `call_next` en `try/except Exception`: marcar `outcome=unexpected_error`, `error_code`, `error.type` y `error.where`; escribir la línea `request` (status 500) y cerrar el span en ERROR en un `finally`; volver a lanzar la excepción. El header `X-Request-ID` del 500 lo pone `problem_response` (T009);
  - si exportar falla, no afecta la respuesta (FR-008).
- [X] T021 [P] [US1] Crear frontend/src/api/reference.ts con `newReference()` (base32 Crockford, `crypto.getRandomValues`, formato data-model.md › Referencia de operación.Formato)
- [X] T022 [US1] En frontend/src/api/client.ts: el middleware pone `X-Request-ID` en cada request; `ApiError` gana `reference`/`occurredAt`; nueva clase `NetworkError`; `unwrap` envuelve los fallos de `fetch` (research.md › R13)
- [X] T023 [US1] En frontend/src/components/ProblemAlert.tsx: aceptar `error?: unknown` además de `message`, mostrar `Código: … · hora` y el texto de red de FR-006
- [X] T024 [US1] Pasar el error a `ProblemAlert` en todas las pantallas que lo usan: frontend/src/features/auth/{LoginPage,RegisterPage}.tsx, accounts/{AccountsPage,AccountForm}.tsx, transactions/{NewTransactionPage,AccountHistoryPage}.tsx, transfers/TransferPage.tsx, summary/SummaryPage.tsx, voice/{VoiceRecorder,VoiceDraftForm}.tsx (SC-002)

**Checkpoint**: quickstart.md › Escenarios 1–4 pasan; T011–T016 verdes.

---

## Phase 4: User Story 2 - Saber qué detectó e interpretó una nota de voz (Priority: P1)

**Goal**: cada nota deja en Phoenix lo detectado (STT), lo interpretado, versiones, costo y,
al confirmar o descartar, los campos corregidos, todo sin contenido.

**Independent Test**: quickstart.md › Escenario 5.

### Tests primero (deben fallar)

- [X] T025 [P] [US2] Ampliar backend/tests/integration/test_voice_redaction.py (exportador en memoria, fakes):
  - `voice.draft` tiene todos los atributos de data-model.md › voice.draft, incluidos `transcript.words`, `draft.null_fields`, `draft.account_resolved` y `voice.result=silence` para transcripción vacía;
  - `voice.transcribe` y `voice.interpret` tienen los atributos OpenInference de data-model.md › voice.transcribe / voice.interpret;
  - ningún span tiene la transcripción, ni nombres de cuenta, ni el prompt.
- [X] T026 [P] [US2] Ampliar backend/tests/unit/infrastructure/test_openai_adapters.py:
  - `llm.model_name` del intérprete viene de `response.model`;
  - los tokens van en `llm.token_count.prompt/completion/total` como atributos de primer nivel;
  - STT registra `prompt.version` y `llm.token_count.prompt_details.audio` si el proveedor lo reporta.
- [X] T027 [P] [US2] Test unitario en backend/tests/unit/infrastructure/test_prompt_versions.py: el hash de `SYSTEM_PROMPT` + `response_schema` de ejemplo y el de `_PROMPT_BASE` están fijados junto a `PROMPT_VERSION`/`SCHEMA_VERSION`/`STT_PROMPT_VERSION`; cambiar el texto sin cambiar la versión hace fallar el test (research.md › R6)
- [X] T028 [P] [US2] Test de integración en backend/tests/integration/api/test_voice_outcome_api.py:
  - `POST /voice-drafts` devuelve `note_id` con el patrón de data-model.md › 5. note_id, también con el tracing apagado;
  - `POST /voice-drafts/{note_id}/outcome` responde 204 con body válido (data-model.md › VoiceDraftOutcome.outcome, VoiceDraftOutcome.corrected_fields) y 422 con campo desconocido, repetidos, `discarded` con campos o `note_id` mal formado;
  - responde 401 sin sesión y 403 sin CSRF;
  - emite `voice.outcome` con los atributos y el link de data-model.md › voice.outcome;
  - no cambia la cuota.
- [X] T029 [P] [US2] Test unitario de `correctedFields(draft, submitted)` en frontend/tests/unit/voice.test.tsx: cada `CorrectableField` (data-model.md › CorrectableField) se detecta; `account` = cuenta u origen y `to_account` = destino; sin cambios → `[]`; cambiar tipo de gasto a transferencia marca `kind` y los campos de cuenta afectados
- [X] T030 [P] [US2] Test de componente en frontend/tests/unit/voice.test.tsx: al confirmar con éxito se llama `recordVoiceOutcome(note_id, confirmed, fields)` después de la mutación de 001; al descartar, con `discarded` y `[]`; si `recordVoiceOutcome` falla por red o 5xx se reintenta una vez; si vuelve a fallar, no se muestra error y el flujo sigue

### Implementación

- [X] T031 [US2] En backend/src/finanzas/infrastructure/ai/openai_interpreter.py: constantes `PROMPT_VERSION`/`SCHEMA_VERSION`; span con `openinference.span.kind=LLM`, `llm.provider`, `llm.model_name=response.model`, `prompt.version`, `schema.version` y `llm.token_count.*` (data-model.md › voice.interpret)
- [X] T032 [US2] En backend/src/finanzas/infrastructure/ai/openai_stt.py: `STT_PROMPT_VERSION` y atributos OpenInference de data-model.md › voice.transcribe (tokens de audio si vienen)
- [X] T033 [US2] En backend/src/finanzas/application/voice.py, `VoiceDraftResult` incluye las métricas sin contenido que necesita el span: n.º de cuentas y categorías del contexto, n.º de palabras de la transcripción y transcripción vacía → `silence`. El texto no sale del caso de uso salvo en `transcript`, como hoy
- [X] T034 [US2] En backend/src/finanzas/api/routes/voice.py:
  - `voice.draft` escribe los atributos de data-model.md › voice.draft (UA vía `browser_family`, `duration_bucket`, `draft.null_fields`, `*_resolved`);
  - la respuesta incluye `note_id`;
  - nuevo `POST /voice-drafts/{note_id}/outcome` (`record_voice_outcome`, auth + CSRF) que valida con `VoiceDraftOutcomeIn` en backend/src/finanzas/api/schemas.py (data-model.md › VoiceDraftOutcome.outcome, VoiceDraftOutcome.corrected_fields, CorrectableField; `note_id` según data-model.md › 5. note_id), tiene su propio limitador (`voice_outcome_limiter`, 30/min; *cambio en implementación*: compartir `voice_limiter` gastaría el límite de 3 notas/min) para evitar un flujo masivo de spans, emite el span `voice.outcome` con link y la línea de log `voice_outcome`, y responde 204 (research.md › R7).
- [X] T035 [P] [US2] Crear frontend/src/features/voice/corrections.ts con `correctedFields()` puro, que devuelve solo valores de data-model.md › CorrectableField, sin repetidos (data-model.md › VoiceDraftOutcome.corrected_fields)
- [X] T036 [US2] En frontend/src/features/voice/api.ts y hooks.ts, agregar `recordVoiceOutcome` / `useRecordVoiceOutcome`, con **un** reintento ante error de red o 5xx (meta SC-006 ≥ 95 %) y `console.warn` si falla de nuevo, sin mostrar error al usuario. En frontend/src/features/voice/VoiceDraftForm.tsx, llamarlo tras confirmar con éxito o al descartar, pasando el `note_id` del resultado

**Checkpoint**: quickstart.md › Escenario 5 pasa; Phoenix muestra el costo por nota.

---

## Phase 5: User Story 3 - Vigilar la deriva de la calidad de la voz (Priority: P2)

**Goal**: tasa de corrección por campo y por versión, y procedimiento de reevaluación ante
alarma.

**Independent Test**: quickstart.md › Escenario 6.

### Tests primero (deben fallar)

- [X] T037 [P] [US3] Test unitario en backend/tests/unit/evals/test_drift_report.py: dado un conjunto de spans `voice.draft`/`voice.outcome` en memoria (sin Phoenix), `compute_rates()` une por `voice.note_id` y devuelve el % de corrección por campo y el % de descarte agrupados por (`llm.model_name`, `prompt.version`, modelo STT); las notas sin outcome se reportan aparte

### Implementación

- [X] T038 [US3] Crear backend/evals/voice/drift_report.py (`python -m evals.voice.drift_report --since 7d [--annotate]`):
  - lee spans de Phoenix con `arize-phoenix-client`;
  - usa `compute_rates()` e imprime una tabla markdown;
  - con `--annotate`, escribe la anotación `correction` (score = `corrected.count`, label = `voice.decision`) en cada span `voice.draft` (research.md › R8).
- [X] T039 [P] [US3] Crear backend/evals/voice/README.md con el procedimiento ante alarma (FR-014):
  - cuándo: tasa de un campo > 2× la del periodo anterior, reporte de usuario o cambio de modelo;
  - cómo: correr `drift_report`, luego `run_eval`, y comparar con `results/` anteriores;
  - dónde se guarda el resultado.

**Checkpoint**: el reporte agrupa por versión con datos de prueba.

---

## Phase 6: User Story 4 - Transferencias a terceros y nombres parecidos (Priority: P2)

**Goal**: "transferí a [tercero]" → gasto; variantes de nombre de cuenta reconocidas con una
regla genérica.

**Independent Test**: quickstart.md › Escenario 7.

### Tests primero (deben fallar)

- [X] T040 [P] [US4] Ampliar backend/evals/voice/cases.yaml con al menos 5 casos de transferencia a terceros (persona, comercio, "a mi cuenta de X" inexistente → `unknown`) y 5 de nombres parecidos:
  - "Nube"/"nú" → Nu y "Davis" → Davi, con un contexto de otro usuario;
  - dos candidatas → null/aclaración;
  - sin parecido → null.
  - El test de backend/tests/unit/evals/test_run_eval.py valida que el YAML carga y que cada caso nuevo tiene su resultado esperado.
- [X] T041 [P] [US4] Ampliar backend/tests/unit/infrastructure/test_openai_adapters.py: `SYSTEM_PROMPT` contiene la regla de transferencia solo entre cuentas propias y la de nombres parecidos, sin nombres de cuenta concretos (la regla es genérica, FR-016)

### Implementación

- [X] T042 [US4] Actualizar `SYSTEM_PROMPT` en backend/src/finanzas/infrastructure/ai/openai_interpreter.py con las reglas de research.md › R10 y subir `PROMPT_VERSION` (actualizar el hash de T027)
- [X] T043 [US4] *(corrida 1 2026-12-07: 43/44, falla caso 43 (banco con dos cuentas); regla ajustada, PROMPT_VERSION 2026-12-07.1. Corrida 2 (`-2.md`): 53/54, nuevos grupos 7/7, 7/7, 10/10, pero caso 23 regresa (origen "unknown" en vez de null); regla de transferencia aclarada, PROMPT_VERSION 2026-12-07.2. Corrida 3 (`-3.md`): 53/54, originales 30/30 pero vuelve a fallar el caso 43 → la regla de cuentas ambiguas pasa a código (`domain/voice.py › drop_ambiguous_accounts`, atributo `interpret.ambiguous_account`); corrida 4 (`-4.md`): **54/54** ✅, cumple SC-007 y SC-003)* Correr `python -m evals.voice.run_eval` una vez con el proveedor real y guardar backend/evals/voice/results/<fecha>.md (meta SC-007: ≥ 90 % en los casos nuevos, sin regresión en los 30 originales)

**Checkpoint**: resultado de la evaluación guardado y con la meta cumplida.

---

## Phase 7: User Story 5 - No gastar notas en grabaciones inútiles (Priority: P3)

**Goal**: Cancelar, silencio, < 1 s y decisión Enviar/Descartar a los 15 s, sin enviar nada
salvo con Enviar.

**Independent Test**: quickstart.md › Escenario 8.

### Tests primero (deben fallar)

- [X] T044 [P] [US5] Tests de `useRecorder` en frontend/tests/unit/voice.test.tsx, con `MediaRecorder` y `AudioContext`/`AnalyserNode` simulados, para las transiciones de data-model.md › 6. Estados del grabador:
  - Cancelar → idle sin callback;
  - RMS máximo bajo el umbral → `no-voice`;
  - < 1000 ms → `no-voice`;
  - 15 s → `limit-reached` con audio retenido;
  - Enviar → callback;
  - Descartar → idle sin callback;
  - sin `AudioContext` → envía normalmente;
  - el micrófono se libera en todos los casos.
- [X] T045 [P] [US5] Test E2E en frontend/tests/e2e/voice.spec.ts: la tabla de quickstart.md › Escenario 8, contando requests a `/voice-drafts` y verificando que la cuota mostrada solo baja con Enviar (SC-008)

### Implementación

- [X] T046 [US5] En frontend/src/features/voice/useRecorder.ts:
  - agregar `cancel()`;
  - medir el RMS con `AnalyserNode` (umbral `VOICE_SILENCE_RMS = 0.02`, exportado);
  - mínimo 1000 ms;
  - el temporizador de 15 s pasa a `limit-reached` en lugar de enviar, con `send()`/`discard()` (research.md › R11).
- [X] T047 [US5] En frontend/src/features/voice/VoiceRecorder.tsx y messages.ts: botón Cancelar mientras graba; mensaje "No escuché nada"; aviso "Llegaste al límite de 15 s" con Enviar/Descartar; foco y `aria-live` accesibles

**Checkpoint**: quickstart.md › Escenario 8 pasa.

---

## Phase 8: User Story 6 - Migrar el modelo de transcripción (Priority: P3)

**Goal**: modelo de STT vigente antes del retiro del actual, sin pérdida de calidad.

**Independent Test**: quickstart.md › Escenario 10.

- [X] T048 [US6] Verificar en la página de deprecaciones del proveedor la fecha de retiro de `gpt-4o-mini-transcribe` y el sucesor recomendado (con snapshot fechado); registrarlo en specs/002-voice-entries/research.md › R3 y actualizar la memoria del proyecto
- [X] T049 [US6] *(2026-12-07: pasa, ver results/2026-12-07-stt.md)* Evaluar el sucesor con las notas reales de la 002 (mismo procedimiento que backend/evals/voice/results/2026-12-06-2.md): calidad no peor y costo < USD 0,003 por nota; guardar backend/evals/voice/results/<fecha>-stt.md
- [X] T050 [US6] *(2026-12-07: default `gpt-transcribe`; API y prompt sin cambios)* Si pasa, cambiar el default de `stt_model` en backend/src/finanzas/config.py y backend/.env.example, ajustar backend/src/finanzas/infrastructure/ai/openai_stt.py si la API difiere (con su test en backend/tests/unit/infrastructure/test_openai_adapters.py) y subir `STT_PROMPT_VERSION` si cambia el prompt

**Checkpoint**: Phoenix muestra el nuevo `llm.model_name` en `voice.transcribe`.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T051 [P] Agregar a frontend/tests/e2e/a11y.spec.ts el estado de error con código y los estados `limit-reached`/`no-voice` del grabador (axe)
- [X] T052 [P] Medir SC-009: duración media de 200 requests (`GET /accounts`, `POST /transactions`) con y sin tracing contra Phoenix local; sobrecarga ≤ 2 ms (SC-009 redefinido 2026-12-07; antes ≤ 5 %). Anotarlo en una sección nueva "Resultados de validación" al final de specs/003-traceability-voice-quality/quickstart.md
- [X] T053 [P] Actualizar README.md (sección "Depurar un reporte": código, `jq`, filtros de Phoenix y precios de modelos en Phoenix) y CHANGELOG.md (código de referencia en errores, grabador mejorado, reglas de interpretación)
- [X] T054 [P] Actualizar docs/adr/0005-proteccion-datos.md: telemetría de todas las operaciones, `user.id` seudónimo, retención de 90 días y lo que nunca se registra (data-model.md › Reglas generales)
- [X] T055 *(gates OK 2026-12-06: backend 484 tests, cobertura 96 % global / 99 % dominio, pip-audit y pnpm audit limpios, vitest 136, build, Playwright 36; quickstart 1, 2, 4, 6, 8 y 9 validados a mano, 3 por tests. 2026-12-07: escenario 5 ✅ (confirmadas con `corrected.*` y un borrador descartado → `voice.decision=discarded`); escenario 7 ✅ (T043, corrida 4: 54/54))* Correr los quality gates completos (ruff, mypy, pytest con cobertura ≥ 90 % dominio y ≥ 80 % global, pip-audit, lint/typecheck/vitest/build/pnpm audit, Playwright) y validar a mano quickstart.md › Escenarios 1–9

---

## Dependencies & Execution Order

- **Setup (T001–T002)** → **Foundational (T003–T010)** → historias.
- **US1 (T011–T024)** depende solo de Foundational. Es el MVP.
- **US2 (T025–T036)** depende de Foundational. Usa el span raíz de US1 (T020) para que las
  notas cuelguen de su request, pero sus tests son independientes.
- **US3 (T037–T039)** depende de US2 (`voice.outcome` y atributos de versión).
- **US4 (T040–T043)** depende de T027/T031 (versionado del prompt). T043 requiere T042.
- **US5 (T044–T047)** es independiente del backend; puede ir en paralelo con US1–US4.
- **US6 (T048–T050)** depende de T032 (versionado de STT) y de la fecha confirmada.
- **Polish (T051–T055)** al final.

Dentro de cada fase: tests → infraestructura/aplicación → API → frontend.

## Parallel Examples

```text
Foundational tests:  T003, T004, T005 en paralelo
US1 tests:           T011, T012, T013, T014, T015, T016 en paralelo
US1 frontend ‖ back: T021–T024 en paralelo con T017–T020
US2 tests:           T025, T026, T027, T028, T029, T030 en paralelo
US5 completa:        T044–T047 en paralelo con US1–US4 (solo frontend/voice; ojo con
                     VoiceRecorder.tsx, que también toca T024: integrar en secuencia)
Polish:              T051, T052, T053, T054 en paralelo
```

## Implementation Strategy

1. **MVP**: Setup + Foundational + US1. Cualquier reporte de usuario se puede rastrear por
   código o por usuario + hora; es el objetivo principal de la feature.
2. **Incremento 2**: US2. Diagnóstico de notas de voz y costo en Phoenix.
3. **Incremento 3**: US4 + US5. Menos errores de interpretación y menos cuota desperdiciada
   (US5 se puede adelantar porque es solo frontend).
4. **Incremento 4**: US3. Deriva (necesita algunas semanas de datos de US2 para ser útil).
5. **US6** con fecha límite externa: hacerla antes de 2027-02-26 aunque el resto no haya
   terminado.
6. **Cierre**: Polish y quality gates.
