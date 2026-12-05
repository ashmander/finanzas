# Quickstart: Registro de Movimientos por Voz

Guía de validación end-to-end. Contrato en [contracts/openapi.yaml](./contracts/openapi.yaml);
modelo en [data-model.md](./data-model.md).

## Prerrequisitos

- Feature 001 funcionando (backend + frontend en local, ver su quickstart).
- API key de OpenAI **solo para desarrollo** con límite mensual en el panel (p. ej. USD 2).
- Opcional: Docker para Phoenix.

## Configuración (`backend/.env`)

```dotenv
FINANZAS_STT_PROVIDER=openai          # openai | disabled
FINANZAS_LLM_PROVIDER=openai          # openai | disabled
FINANZAS_OPENAI_API_KEY=sk-...        # key de desarrollo; nunca commitear
FINANZAS_STT_MODEL=gpt-4o-mini-transcribe
FINANZAS_LLM_MODEL=gpt-5.4-mini       # verificar precio vigente
# FINANZAS_LLM_BASE_URL=http://localhost:11434/v1   # para usar Ollama en vez de OpenAI
FINANZAS_VOICE_MAX_SECONDS=15
FINANZAS_VOICE_MAX_BYTES=524288
FINANZAS_VOICE_PER_MINUTE=3
FINANZAS_VOICE_PER_DAY=20
# FINANZAS_OTEL_ENDPOINT=http://localhost:6006/v1/traces   # Phoenix
```

Phoenix (opcional): `docker run -p 6006:6006 arizephoenix/phoenix` → UI en
`http://localhost:6006`.

Migración: `cd backend && uv run alembic upgrade head` (crea `voice_note_usage`).

## Tests automatizados (sin red, costo $0)

```bash
cd backend && uv run pytest            # unit (build_draft, cuota), integración API con fakes,
                                       # contrato (Schemathesis), redacción de logs y spans
cd frontend && pnpm test               # grabadora (MediaRecorder simulado), borrador, confirmación
cd frontend && pnpm test:e2e           # flujo voz → borrador → confirmar con API simulada
```

## Validación manual (proveedor real)

Con cuentas "Nu" (COP), "Bancolombia" (COP) y "Wallet USD" (USD):

| # | Decir | Esperado |
|---|---|---|
| 1 | "ayer pagué 50 mil en Rappi con la Nu" | gasto 50.000 COP, Nu, fecha de ayer; confirmar → saldo Nu −50.000 |
| 2 | "me llegó el sueldo, 3 millones 200 a Bancolombia" | ingreso 3.200.000, Bancolombia, hoy |
| 3 | "pasé 200 mil de Bancolombia a la Nu" | transferencia 200.000 Bancolombia → Nu |
| 4 | "pagué 30 mil de almuerzo" | gasto 30.000, cuenta faltante, no confirmable hasta elegirla |
| 5 | "¿cuánto tengo?" | aviso `unsupported_intent` |
| 6 | "pasé 100 dólares de Wallet USD a la Nu" | aviso `currency_mismatch` |
| 7 | "mañana pago el arriendo, 1 millón 500 con Bancolombia" | aviso `future_date`, no confirmable |
| 8 | silencio 3 s | 422 `audio_unintelligible` |
| 9 | hablar más de 15 s | la grabación se corta sola a los 15 s |
| 10 | 4 notas en menos de un minuto | la 4.ª → 429 con tiempo de espera |

Verificar además:

- `backend` logs: ninguna transcripción, monto, descripción ni nombre de cuenta.
- Phoenix: spans `voice.transcribe` / `voice.interpret` con modelo, latencia, tokens y
  `outcome`, sin textos.
- `GET /api/v1/voice-drafts/quota` refleja las notas usadas del día.

## Evaluación de precisión (una sola vez)

```bash
cd backend && uv run python -m evals.voice.run_eval --input-price <USD/1M entrada> --output-price <USD/1M salida>
# precios del modelo FINANZAS_LLM_MODEL según la página de precios de OpenAI; pide confirmación
# antes de llamar y escribe evals/voice/results/<fecha>.md (nunca sobrescribe una corrida)
```

- Corre las 30 frases de `evals/voice/cases.yaml` contra el intérprete real (sin audio).
- Escribe `evals/voice/results/<fecha>.md`. Éxito: ≥ 27/30 (SC-003) y 0 cuentas o montos
  inventados (SC-006).
- **No repetir** salvo mal funcionamiento observado o cambio de proveedor/modelo (FR-019).
