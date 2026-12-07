# Finanzas

Aplicación personal para registrar cuentas, ingresos, gastos y transferencias, y consultar
saldos e historial por cuenta.

- **Backend**: Python 3.13 · FastAPI · SQLAlchemy · Alembic (`backend/`)
- **Frontend**: React · TypeScript · Vite · TanStack Query (`frontend/`)
- **Proceso**: Spec-Driven Development con [spec-kit](https://github.com/github/spec-kit);
  principios en [`.specify/memory/constitution.md`](.specify/memory/constitution.md)

## Desarrollo

Requisitos: [uv](https://docs.astral.sh/uv/), Node.js 22+ y pnpm, Docker (opcional, para tests
contra PostgreSQL).

Guía completa de setup, quality gates y validación:
[specs/001-account-transactions/quickstart.md](specs/001-account-transactions/quickstart.md).

```bash
# Backend
cd backend && cp .env.example .env && uv sync && uv run alembic upgrade head
uv run fastapi dev src/finanzas/main.py

# Frontend
cd frontend && pnpm install && pnpm dev
```

O todo en contenedores (PostgreSQL + backend + frontend + Phoenix):

```bash
docker compose up --build   # app en http://localhost:5173, Phoenix en http://localhost:6006
```

### Registro por voz (opcional)

Viene apagado (`disabled`): sin configurarlo, el endpoint responde 503 y el resto de la app
funciona igual. Para habilitarlo, en `backend/.env`:

```dotenv
FINANZAS_STT_PROVIDER=openai
FINANZAS_LLM_PROVIDER=openai
FINANZAS_OPENAI_API_KEY=sk-...   # key de desarrollo con límite mensual; nunca commitear
# FINANZAS_OTEL_ENDPOINT=http://localhost:6006/v1/traces   # trazas en Phoenix (opcional)
```

Variables, límites y validación manual:
[specs/002-voice-entries/quickstart.md](specs/002-voice-entries/quickstart.md). Los tests
nunca leen `.env` ni llaman a OpenAI.

## Depurar un reporte

Cuando alguien dice "guardé una transferencia a las 3 pm y salió error":

1. **Con el código** que muestra el error (`Código: 7K3F-9QXA · 3:04 p. m.`):

   ```bash
   docker compose logs backend --no-log-prefix | jq -c 'select(.ref=="7K3F-9QXA")'
   ```

   Muestra la operación (`create_transfer`), el resultado, el código de error
   (`account_archived`), dónde falló (`error_where`) y la duración. En Phoenix
   (http://localhost:6006 › proyecto `default` › Spans) filtra
   `attributes['request']['ref'] == '7K3F-9QXA'` para ver la traza con sus pasos (consultas SQL
   sin valores y llamadas a la voz).
2. **Sin código**: busca el id del usuario a partir de su email
   (`docker compose exec db psql -U finanzas -c "select id from users where email='…'"`) y
   filtra por `user_id`, hora y operación:

   ```bash
   docker compose logs backend --no-log-prefix --since 2h \
     | jq -c 'select(.event=="request" and .user_id=="<id>") | {timestamp,operation,outcome,error_code,ref}'
   ```

3. **"No llegó"**: si la app dijo "No se pudo conectar con el servidor" y el código no aparece
   en los logs, la operación nunca llegó y no se guardó nada.

Notas de voz: cada nota deja en Phoenix lo detectado (modelo, palabras, silencio) y lo
interpretado (tipo, campos vacíos, cuenta resuelta), sin el contenido, y si el usuario corrigió
el borrador. La deriva de calidad se revisa con
[`backend/evals/voice/README.md`](backend/evals/voice/README.md). Si Phoenix no muestra el
costo de un modelo, agrégalo en *Settings › Models*. Nada sensible (montos, descripciones,
nombres de cuenta, emails, transcripciones) llega a logs ni trazas; ambos se conservan unos 90
días. Escenarios completos: [specs/003-traceability-voice-quality/quickstart.md](specs/003-traceability-voice-quality/quickstart.md).

## Producción

La app corre en GCP (Cloud Run + Neon), con Terraform en `infra/`. Guía completa (bootstrap,
secretos, deploy y rollback, invitados, copias, diagnóstico, costos y procedimientos del
titular): [infra/README.md](infra/README.md).

```bash
PROJECT_ID=finanzas-prod-XXXXXX infra/deploy.sh   # desde main limpio: build → migración → deploy
```

En producción, para depurar un reporte, usa Cloud Logging en lugar de `docker compose logs`:
`gcloud logging read 'jsonPayload.ref="7K3F-9QXA"'` (infra/README.md › Diagnóstico).

## Operación y documentación

- Backup / restauración de la base: `backend/scripts/backup.sh backup|restore ARCHIVO`
  (SQLite o PostgreSQL según `FINANZAS_DATABASE_URL`; detener la app antes de restaurar).
- Decisiones de arquitectura: [`docs/adr/`](docs/adr/README.md).
- Próximas features: [`docs/roadmap.md`](docs/roadmap.md).
- Cambios por versión: [`CHANGELOG.md`](CHANGELOG.md).

## Features

| # | Feature | Spec |
|---|---|---|
| 001 | Registro de transacciones y saldos por cuenta | [specs/001-account-transactions](specs/001-account-transactions/spec.md) |
| 002 | Registro de movimientos por voz | [specs/002-voice-entries](specs/002-voice-entries/spec.md) |
| 003 | Trazabilidad, depuración y calidad del registro | [specs/003-traceability-voice-quality](specs/003-traceability-voice-quality/spec.md) |
| 004 | Despliegue a producción para usuarios invitados | [specs/004-production-deploy](specs/004-production-deploy/spec.md) |
