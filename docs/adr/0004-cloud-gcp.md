# ADR 0004: Despliegue en GCP serverless con Neon y OpenAI

- **Estado**: Aceptado. Implementado en la feature 004: región `us-east1` (GCP) con Neon en
  `aws-us-east-1` y trazas en Arize AX (Phoenix Cloud cerró); detalle en [ADR 0006](0006-infra-como-codigo-y-servicio-unico.md)
- **Fecha**: 2026-12-04
- **Feature**: [002-voice-entries](../../specs/) (registro por voz)

## Contexto

Hoy la app es de uso personal y corre en local. Más adelante se quiere usar desde el celular
en cualquier momento y, eventualmente, abrirla a más usuarios con suscripción. Prioridades:
pagar por uso (costo fijo ≈ 0 mientras haya un solo usuario), poca operación y cumplir la
Ley 1581 ([ADR 0005](0005-proteccion-datos.md)). Hay experiencia previa en GCP y AWS.

La feature 002 necesita transcripción de audio (STT) y un LLM para interpretar la nota. Correr
modelos abiertos (Ollama) en la nube exige GPU, que encendida cuesta cientos de USD al mes.

## Decisión

- **Nube**: GCP, región de EE.UU. (país adecuado según la SIC, simplifica transferencias).
- **Cómputo**: Cloud Run para backend y frontend, `min-instances=0` (escala a cero).
- **Base de datos**: **Neon** (Postgres serverless, escala a cero), región EE.UU. Solo cambia
  `DATABASE_URL`; SQLAlchemy, Alembic y los tests siguen igual. Cloud SQL se descarta por su
  costo fijo (~USD 10–30/mes).
- **Backups**: `backup.sh` (`pg_dump`) a Cloud Storage disparado por Cloud Scheduler, además
  del historial propio de Neon (constitución V: backups con restauración probada).
- **IA**: OpenAI para STT (`gpt-transcribe`; antes `gpt-4o-mini-transcribe`, retirado 2027-02-26) y LLM (modelo *mini*), detrás de los
  ports `SpeechToText` e `IntentParser`. El proveedor se elige por configuración
  (`STT_PROVIDER`, `LLM_PROVIDER`); Ollama, Claude u otros quedan como adapters alternativos.
  No se despliegan modelos propios en GPU.
- **Secretos**: Secret Manager; una API key de OpenAI distinta por entorno (local/producción)
  con límite mensual de gasto en el panel de OpenAI.
- **Observabilidad**: Arize Phoenix (Phoenix Cloud o contenedor en Cloud Run) con trazas
  redactadas (sin montos, descripciones, nombres de cuenta ni transcripciones).
- **Control de costo**: alerta de presupuesto en GCP (p. ej. USD 10/mes).

### Costo estimado (un usuario, ~300 notas de voz/mes)

| Pieza | USD/mes |
|---|---|
| Cloud Run (free tier) | ~0 |
| Neon (free tier) | 0 |
| OpenAI STT + LLM (~USD 0,0013–0,0025 por nota) | ~0,40–0,75 |
| Secret Manager, Artifact Registry, Cloud Storage | ~0–0,20 |
| Dominio (opcional) | ~1 |
| **Total** | **< USD 1–2** |

Precios aproximados a la fecha; verificar antes de desplegar. Con el saldo prepagado actual de
OpenAI (USD 4,90) la IA cubre ~7–12 meses a 10 notas/día (los créditos vencen al año).

## Alternativas consideradas

- **AWS** (Fargate/App Runner + RDS o Aurora Serverless v2 + Bedrock/Transcribe): viable, más
  piezas y algo más de costo fijo.
- **Ollama en GPU** (Cloud Run GPU o EC2): datos sin salir de la nube propia, pero costo y
  arranques en frío altos para este volumen.
- **DeepSeek API oficial**: precio similar, pero procesa datos en China (no adecuado según la
  SIC); solo aceptable vía proveedor que lo sirva en EE.UU.
- **Acceso remoto a la Mac vía Tailscale**: opción gratuita intermedia antes de desplegar; exige
  la Mac encendida.

## Consecuencias

- Costo fijo ~0 con un usuario; el gasto crece con el uso.
- Arranques en frío de ~2–4 s (Cloud Run + Neon despertando) tras un rato sin uso.
- Dependencia de proveedores externos de IA; mitigada por los ports intercambiables.
- Al crecer en usuarios conviene reevaluar Neon (plan pago) y el modelo de IA según precisión
  y costo medidos.
