# Implementation Plan: Registro de Movimientos por Voz

**Branch**: `002-voice-entries` | **Date**: 2026-12-04 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-voice-entries/spec.md`

## Summary

El usuario graba una nota de hasta 15 s; el backend la transcribe y la interpreta (OpenAI por
defecto, detrás de ports intercambiables) y devuelve un **borrador no persistido** de gasto,
ingreso o transferencia resuelto contra sus cuentas y categorías. El usuario lo edita y confirma
usando los endpoints existentes de la feature 001, que revalidan todo. Límites: 512 KB, 3 notas por
minuto, 20 por día local. Audio y transcripción nunca se almacenan ni se loguean; trazas
redactadas a Phoenix. Detalle en [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript 5.x strict (frontend)

**Primary Dependencies**: existentes de 001 + **nuevas**: `openai` (SDK oficial; STT y
structured outputs, también sirve para Ollama vía `base_url`), `opentelemetry-sdk` y
`opentelemetry-exporter-otlp-proto-http` (ya transitivas en el lockfile; se declaran
explícitas), `pyyaml` (solo grupo dev, para el eval). Frontend: sin dependencias nuevas
(`MediaRecorder` nativo).

**Storage**: SQLite (dev) / PostgreSQL (CI y producción). Una tabla nueva `voice_note_usage`.

**Testing**: pytest con fakes de `SpeechToText`/`EntryInterpreter` (sin red), Hypothesis para
parseo de montos del borrador, Schemathesis con el delta de contrato, test de redacción de logs y
de spans (exportador en memoria) · Vitest con `MediaRecorder` simulado · Playwright con API
simulada.

**Target Platform**: servidor Linux (contenedor) + navegadores modernos con `MediaRecorder`
(Chrome, Firefox, Safari ≥ 14.1) en contexto seguro (HTTPS o localhost).

**Project Type**: web application (backend API + frontend SPA), sobre la estructura de 001.

**Performance Goals**: borrador en < 5 s p90 para notas ≤ 15 s (SC-002); registro completo
< 20 s (SC-001).

**Constraints**: audio ≤ 15 s y ≤ 512 KB; 3/min y 20/día por usuario; sin persistir audio ni
transcripción; sin datos sensibles en logs/trazas; costo IA < USD 0,003 por nota (SC-007);
timeout 10 s por llamada al proveedor.

**Scale/Scope**: uso personal (decenas de usuarios a futuro); 1 endpoint de interpretación,
1 de cuota, 1 tabla, 1 pantalla/componente de voz.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio | Cumplimiento en este plan | Estado |
|---|---|---|
| I. Integridad Financiera | Monto del LLM llega como string y se parsea con `Money` en la moneda de la cuenta (sin float, sin redondeo silencioso: decimales inválidos → faltante). El registro real pasa por los casos de uso de 001 (inmutables, reversos). | ✅ |
| II. Test-First | Tests antes de impl.; `build_draft` y cuota con unit tests (dominio ≥ 90 %); API con fakes; contrato; redacción. Tests deterministas sin red. El eval con proveedor real queda **fuera** de la suite (script manual, una vez). | ✅ |
| III. Capas | Ports `SpeechToText`/`EntryInterpreter` en `domain`; `build_draft` puro en `domain/voice.py`; caso de uso `VoiceDraftService` en `application`; adapters OpenAI en `infrastructure/ai`; ruta en `api`. Frontend: componente, hooks Query, cliente generado. | ✅ |
| IV. Contrato primero | [contracts/openapi.yaml](./contracts/openapi.yaml) (delta, `/api/v1`), RFC 9457 con `code`, cliente TS regenerado. | ✅ |
| V. Seguridad y privacidad | Auth + CSRF en el endpoint; audio solo en memoria; `SENSITIVE_KEYS` ampliado; errores de proveedor genéricos; datos mínimos al LLM; key por env; mitigación de prompt injection (schema estricto + enums + solo borrador); rate limit + cuota; ADR 0005. | ✅ |
| VI. Tipado / calidad | `mypy --strict` (SDK `openai` tipado), ruff, TS strict. | ✅ |
| VII. Observabilidad | Spans OTel manuales con lista blanca de atributos; errores de proveedor tipados → 502; voz deshabilitada → 503; `/health` sin cambios. | ✅ |
| VIII. Simplicidad | Sin persistir borradores; un solo adapter compatible OpenAI; sin LangChain/LiteLLM; sin ffmpeg; dependencias nuevas justificadas arriba. | ✅ |

**Resultado pre-research**: PASS. **Re-check post-diseño**: PASS — el diseño añade una tabla y
un endpoint sin violar principios. Riesgo aceptado documentado: duración declarada por el cliente
(acotada por tamaño y cuota, R6).

## Project Structure

### Documentation (this feature)

```text
specs/002-voice-entries/
├── plan.md              # This file
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   └── openapi.yaml     # Phase 1 (delta sobre 001)
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
backend/
├── .env.example                         # + variables FINANZAS_STT_*, LLM_*, VOICE_*, OTEL_*
├── migrations/versions/
│   └── 0002_voice_note_usage.py         # nueva
├── evals/voice/                         # nuevo, fuera de pytest y CI
│   ├── cases.yaml                       # 30 frases + contexto + esperado
│   ├── run_eval.py
│   └── results/
├── src/finanzas/
│   ├── config.py                        # + settings de voz/proveedores/OTel
│   ├── domain/
│   │   ├── voice.py                     # nuevo: InterpretationContext, Interpretation,
│   │   │                                #   VoiceDraft, build_draft, avisos
│   │   ├── errors.py                    # + errores de audio, cuota, proveedor
│   │   └── ports.py                     # + SpeechToText, EntryInterpreter, VoiceUsageRepository
│   ├── application/
│   │   └── voice.py                     # nuevo: VoiceDraftService (cuota, contexto, orquesta)
│   ├── infrastructure/
│   │   ├── ai/                          # nuevo
│   │   │   ├── openai_stt.py
│   │   │   ├── openai_interpreter.py    # prompt + JSON schema estricto
│   │   │   └── factory.py               # selección por config (openai | disabled)
│   │   ├── tracing.py                   # nuevo: setup OTel + atributos permitidos
│   │   ├── logging.py                   # + SENSITIVE_KEYS
│   │   ├── models.py                    # + VoiceNoteUsageModel
│   │   └── repositories.py              # + SqlAlchemyVoiceUsageRepository
│   └── api/
│       ├── rate_limit.py                # LoginRateLimiter → FixedWindowRateLimiter reutilizable
│       ├── schemas.py                   # + VoiceDraftResult, VoiceQuota
│       ├── errors.py                    # + mapeos 409/413/422/429/502/503
│       └── routes/voice.py              # nuevo: POST /voice-drafts, GET /voice-drafts/quota
└── tests/
    ├── fakes.py                         # + FakeSpeechToText, FakeEntryInterpreter, usage repo
    ├── unit/domain/test_voice.py
    ├── unit/application/test_voice.py
    ├── integration/api/test_voice_api.py
    ├── integration/test_voice_redaction.py   # logs + spans sin datos sensibles
    └── contract/test_openapi_contract.py     # + delta 002

frontend/
├── src/
│   ├── api/schema.d.ts                  # regenerado
│   └── features/voice/                  # nuevo
│       ├── VoiceRecorder.tsx            # MediaRecorder, 15 s, cuenta regresiva, permisos
│       ├── VoiceDraftForm.tsx           # borrador editable → mutaciones de 001
│       ├── useRecorder.ts
│       ├── api.ts
│       ├── hooks.ts                     # useInterpretVoice, useVoiceQuota
│       └── messages.ts                  # textos de avisos/errores
└── tests/
    ├── unit/voice.test.tsx
    └── e2e/voice.spec.ts
```

**Structure Decision**: misma estructura web de 001 (`backend/` + `frontend/`); la feature
agrega un módulo vertical `voice` en cada capa y un paquete `infrastructure/ai` para adapters de
proveedores. El eval vive en `backend/evals/` fuera de `tests/` para que nunca corra en CI.

## Complexity Tracking

Sin violaciones de la constitución que justificar.
