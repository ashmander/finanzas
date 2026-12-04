# Data Model: Registro de Movimientos por Voz

Reutiliza `User`, `Account`, `Category`, `Transaction`, `Transfer` de
[001](../001-account-transactions/data-model.md). Solo **una tabla nueva**; el resto son objetos
en memoria.

## Persistido

### `voice_note_usage` (nueva, migración Alembic `0002_voice_note_usage`)

Cuota diaria (FR-015). Una fila por usuario y día local.

| Campo | Tipo | Reglas |
|---|---|---|
| `user_id` | UUID FK → `users.id` ON DELETE CASCADE | PK compuesta |
| `usage_date` | DATE | día en la zona horaria del usuario; PK compuesta |
| `count` | INTEGER | `≥ 0`, `CHECK (count >= 0)` |

- Incremento: upsert `count = count + 1` tras un resultado útil (R6).
- Lectura: `count` del día local actual; ausencia = 0.
- No guarda contenido de notas; filas viejas pueden purgarse (> 30 días) sin impacto.

## En memoria (dominio, `domain/voice.py`)

### `InterpretationContext`

Lo único que se envía al intérprete (FR-012).

| Campo | Contenido |
|---|---|
| `today` | fecha local del usuario |
| `accounts` | lista de `{ref: "a1", name, currency}` de cuentas **activas** |
| `categories` | lista de `{ref: "c1", name, kind: income/expense}` visibles |

Mapa privado `ref → UUID` para resolver la respuesta; nunca sale del backend.

### `Interpretation` (salida cruda del intérprete, validada por schema)

| Campo | Tipo |
|---|---|
| `kind` | `expense` \| `income` \| `transfer` \| `unsupported` \| `multiple` |
| `account_ref` | ref `a*` del contexto, `unknown` (nombra una cuenta fuera del contexto, p. ej. archivada) o `null` (no menciona cuenta) |
| `from_account_ref` | ref `a*` del contexto, `unknown` (nombra una cuenta fuera del contexto, p. ej. archivada) o `null` (no menciona cuenta) |
| `to_account_ref` | ref `a*` del contexto, `unknown` (nombra una cuenta fuera del contexto, p. ej. archivada) o `null` (no menciona cuenta) |
| `category_ref` | ref `c*` del contexto o `null` |
| `amount` | string decimal o `null` |
| `date` | `YYYY-MM-DD` o `null` |
| `description` | string ≤ 140 o `null` |

### `VoiceDraft` (resultado de `build_draft`, devuelto al cliente)

| Campo | Tipo | Reglas |
|---|---|---|
| `kind` | `expense` \| `income` \| `transfer` \| `null` | `null` si `unsupported`/`multiple` |
| `account_id` | UUID \| `null` | gasto/ingreso; si hay una sola cuenta activa y no se mencionó (`null`), se propone esa; `unknown` o ref inexistente → faltante |
| `from_account_id`, `to_account_id` | UUID \| `null` | transferencia; distintas; misma moneda |
| `amount` | string decimal \| `null` | parseado con `Money` en la moneda de la cuenta; inválido → `null` |
| `currency` | ISO 4217 \| `null` | de la cuenta resuelta |
| `transaction_date` | date | `null` en interpretación → hoy local |
| `description` | string \| `null` | ≤ 140 |
| `category_id` | UUID \| `null` | solo categorías existentes del tipo correcto |
| `missing_fields` | lista de `account`, `from_account`, `to_account`, `amount` | no confirmable si no está vacía |
| `notices` | lista de códigos | ver abajo |
| `confirmable` | boolean | `true` si `kind` no es null, `missing_fields` está vacío y no hay avisos bloqueantes (`future_date`, `currency_mismatch`, `same_account`, `invalid_amount`, `unsupported_intent`, `multiple_entries`) |

**Avisos (`notices`)**

| Código | Cuándo |
|---|---|
| `unsupported_intent` | la nota no es gasto/ingreso/transferencia |
| `multiple_entries` | la nota describe más de un movimiento |
| `future_date` | fecha posterior a hoy (no confirmable, FR-007 de 001) |
| `currency_mismatch` | transferencia entre cuentas de monedas distintas |
| `same_account` | origen = destino |
| `invalid_amount` | monto no interpretable o con decimales no admitidos |

### Estados del borrador (solo cliente)

```text
grabando → enviando → borrador (editable) ─┬─ confirmar → movimiento registrado (001)
                                           └─ descartar → nada
                    → error / aclaración → regrabar o completar a mano
```

## Validaciones resumidas

- Audio: `≤ 512 KB`, `duration_ms ≤ 15500`, MIME en lista permitida, no vacío.
- Cuota: `count < 20` por día local; `≤ 3` por minuto.
- El servidor **no confía** en el borrador al confirmar: la confirmación pasa por los endpoints
  de 001, que revalidan todo.
