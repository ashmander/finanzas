# Implementation Plan: Trazabilidad, depuración y calidad del registro

**Branch**: `feat/003-traceability-voice-quality` | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/003-traceability-voice-quality/spec.md`

## Summary

Cada petición lleva una **referencia corta** (`7K3F-9QXA`) generada por el cliente y aceptada
por el servidor en `X-Request-ID`. La referencia aparece en el mensaje de error, en una línea de
log enriquecida (usuario seudónimo, operación, resultado, código de error, dónde falló) y en un
**span raíz por request** exportado a Phoenix, con pasos de base de datos y de proveedores como
hijos. Así un reporte se encuentra por código o por usuario + hora + operación, sin datos
sensibles (lista blanca, pila saneada).

En voz:

- Los spans usan atributos OpenInference (costo en Phoenix) y versionan modelo, prompt y
  esquema.
- Registran lo detectado y lo interpretado sin contenido.
- Un endpoint de telemetría recibe confirmado/descartado y qué campos se corrigieron. Un
  script fuera de la app calcula la deriva y anota Phoenix.

Además: prompt con reglas genéricas (transferencia a terceros = gasto, nombres parecidos),
evaluación ampliada, grabador con Cancelar, silencio, < 1 s y decisión al llegar a 15 s,
migración del modelo de STT y retención de 90 días. Detalle en [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript 5.x strict (frontend).

**Primary Dependencies**: las de 001/002 y además:

- `opentelemetry-instrumentation-sqlalchemy` (runtime): pasos de DB.
- `arize-phoenix-client` (solo dev): script de deriva.
- Frontend: sin dependencias nuevas (Web Audio, `crypto`).

**Storage**: sin cambios de esquema ni migraciones. Telemetría en logs de Docker (driver
`local` con rotación) y Phoenix (retención 90 días).

**Testing**:

- pytest con exportador de spans en memoria:
  - span raíz y atributos por operación;
  - redacción: recorre **todas** las operaciones de la API con datos centinela y verifica que
    no aparezcan en logs ni spans (SC-004);
  - pila saneada;
  - `outcome` endpoint;
  - hash de prompt ↔ versión.
- Contrato con el delta.
- Vitest: referencia en `ApiError`/`NetworkError`, `ProblemAlert`, estados del grabador con
  `AudioContext`/`MediaRecorder` simulados, cálculo de campos corregidos.
- Playwright: código visible en un error, flujo Cancelar/15 s.
- Evaluación con proveedor real fuera de CI.

**Target Platform**: igual que 002 (contenedor Linux + navegadores con `MediaRecorder`; Web
Audio opcional).

**Project Type**: web application (backend API + SPA), sobre la estructura existente.

**Performance Goals**: sobrecarga ≤ 5 % por operación (SC-009). Spans en `BatchSpanProcessor`
(exportación asíncrona) y una línea de log por request. Encontrar una operación en < 2 min con
código (SC-001).

**Constraints**:

- Nada sensible en logs ni spans (V, FR-009).
- Phoenix caído no afecta la app (FR-008).
- El endpoint `outcome` nunca bloquea ni muestra error al usuario.
- La evaluación con proveedor real se corre solo ante alarma.

**Scale/Scope**: uso personal. 1 endpoint nuevo, 1 campo nuevo en Problem y en VoiceDraftResult,
1 middleware ampliado, 1 componente de error ampliado, 1 hook de grabación ampliado y 1 script.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio | Cumplimiento en este plan | Estado |
|---|---|---|
| I. Integridad Financiera | No toca dinero ni movimientos; `outcome` no persiste nada; el registro sigue por los casos de uso de 001. | ✅ |
| II. Test-First | Tests antes de implementar: redacción en todas las operaciones (regresión de SC-004), atributos de span, saneado de pila, estados del grabador. Deterministas: exportador en memoria, reloj y aleatoriedad inyectados (generador de ref). La evaluación queda fuera de la suite. | ✅ |
| III. Capas | Telemetría en `infrastructure` (logging, tracing) y `api` (middleware, handlers, ruta `outcome`). Las reglas de prompt quedan en el adapter. Sin cambios en `domain` salvo constantes de enumeración si hacen falta. Frontend: referencia en el cliente API; grabador en el hook; UI solo muestra. | ✅ |
| IV. Contrato primero | Delta en [contracts/openapi.yaml](./contracts/openapi.yaml), compatible hacia atrás (campos y endpoint nuevos); `/api/v1`; RFC 9457 + `reference`; cliente TS regenerado. | ✅ |
| V. Seguridad y privacidad | Lista blanca única para spans y `SENSITIVE_KEYS` en logs; ruta como plantilla (sin query); UA reducido a familia; mensaje de excepción eliminado; `user.id` seudónimo; retención de 90 días; `outcome` con auth + CSRF y enum cerrado. | ✅ |
| VI. Tipado / calidad | `mypy --strict` (la instrumentación OTel está tipada), ruff, TS strict. | ✅ |
| VII. Observabilidad | Es el objeto de la feature: correlación por request extendida a cliente, log y traza; errores inesperados con contexto sin filtrar detalles; sin `except: pass` (el cliente de `outcome` registra en consola y sigue). | ✅ |
| VIII. Simplicidad | Sin tablas, sin panel propio, sin auto-instrumentación de FastAPI/OpenAI; 1 dependencia runtime y 1 dev, justificadas en research; deriva con un script, no un servicio. | ✅ |

**Resultado pre-research**: PASS. **Re-check post-diseño**: PASS.

Riesgos aceptados y documentados:

- R7: `corrected_fields` lo declara el cliente; si alguien lo falsifica solo distorsiona sus
  propias métricas.
- R9: en local, los logs de Docker rotan por tamaño, no por días.

## Project Structure

### Documentation (this feature)

```text
specs/003-traceability-voice-quality/
├── plan.md              # This file
├── research.md          # Phase 0
├── data-model.md        # Phase 1: catálogo de campos de log y atributos de span
├── quickstart.md        # Phase 1
├── contracts/
│   └── openapi.yaml     # Phase 1 (delta sobre 001 y 002)
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
docker-compose.yml                       # Phoenix con versión fija + retención 90 d; logging del backend
backend/
├── pyproject.toml                       # + opentelemetry-instrumentation-sqlalchemy; dev: arize-phoenix-client
├── .env.example                         # + FINANZAS_STT_MODEL nuevo default (R12)
├── evals/voice/
│   ├── cases.yaml                       # + casos de transferencia a terceros y nombres parecidos
│   ├── drift_report.py                  # nuevo (R8)
│   ├── README.md                        # nuevo: procedimiento ante alarma (FR-014)
│   └── results/                         # + resultado de la evaluación ampliada y de la migración
├── src/finanzas/
│   ├── config.py                        # defaults de modelos con snapshot
│   ├── infrastructure/
│   │   ├── logging.py                   # ref, user_id, operation, outcome, error_code; safe_exc_info
│   │   ├── tracing.py                   # span raíz, lista blanca ampliada (data-model), OpenInference,
│   │   │                                #   instrumentación SQLAlchemy, note_id, UA → familia
│   │   └── ai/
│   │       ├── openai_stt.py            # STT_PROMPT_VERSION, atributos OpenInference
│   │       └── openai_interpreter.py    # PROMPT_VERSION, SCHEMA_VERSION, reglas R10, response.model
│   ├── application/voice.py             # devuelve conteos/estado para el span (sin texto)
│   └── api/
│       ├── deps.py                      # liga user_id al contexto al autenticar
│       ├── errors.py                    # reference en Problem; outcome/error_code en request.state
│       ├── schemas.py                   # Problem.reference, VoiceDraftResultOut.note_id, VoiceDraftOutcomeIn
│       └── routes/voice.py              # atributos de voice.draft; POST /voice-drafts/{note_id}/outcome
└── tests/
    ├── integration/test_request_tracing.py    # nuevo: span raíz, log por operación, ref, user
    ├── integration/test_redaction_all.py      # nuevo: datos centinela en todas las operaciones (SC-004)
    ├── integration/api/test_voice_outcome_api.py
    ├── unit/infrastructure/test_logging.py    # safe_exc_info, generación/validación de ref
    ├── unit/infrastructure/test_prompt_versions.py
    └── contract/test_openapi_contract.py      # + delta 003

frontend/
├── src/
│   ├── api/
│   │   ├── client.ts                    # ref por request, ApiError.reference/occurredAt, NetworkError
│   │   ├── reference.ts                 # nuevo: generador base32 Crockford
│   │   └── schema.d.ts                  # regenerado
│   ├── components/ProblemAlert.tsx      # muestra código + hora; mensaje de red
│   └── features/
│       ├── */*.tsx                      # pasan el error a ProblemAlert
│       └── voice/
│           ├── useRecorder.ts           # cancel, silencio (AnalyserNode), < 1 s, limit-reached
│           ├── VoiceRecorder.tsx        # botones Cancelar / Enviar / Descartar, "No escuché nada"
│           ├── VoiceDraftForm.tsx       # calcula corrected_fields; envía outcome
│           ├── corrections.ts           # nuevo: diff borrador ↔ formulario (puro, testeable)
│           ├── api.ts / hooks.ts        # + recordVoiceOutcome
│           └── messages.ts
└── tests/
    ├── unit/reference.test.ts
    ├── unit/problemAlert.test.tsx
    ├── unit/voice.test.tsx              # + grabador y outcome
    └── e2e/{errors,voice}.spec.ts
```

**Structure Decision**: misma estructura web (`backend/` + `frontend/`). La trazabilidad
general vive en `infrastructure/logging.py`, `infrastructure/tracing.py` y en los handlers y
middleware de `api`, sin tocar `domain` ni los casos de uso de 001. Lo de voz extiende los
módulos de la 002. El script de deriva va con el eval en `backend/evals/`, fuera de CI.

## Complexity Tracking

Sin violaciones de la constitución que justificar.
