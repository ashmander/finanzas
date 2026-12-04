# Data Model: Registro de Transacciones y Saldos por Cuenta

Ver decisiones en [research.md](./research.md). Todos los IDs son UUID v7 (ordenables por tiempo).
Montos en DB: entero en unidades menores (`*_minor`). Timestamps: UTC con zona.

## Glosario (spec ↔ código)

| Spec (español) | Código / API |
|---|---|
| Cuenta | `Account` |
| Transacción | `Transaction` |
| Ingreso / Gasto | `income` / `expense` |
| Anular | `void` (acción) |
| Reverso | `reversal` (transacción creada al anular) |
| Anulada | `is_voided` (derivado) |
| Transferencia | `Transfer` (`transfer_in` / `transfer_out`) |
| Archivar / Reactivar | `archive` / `unarchive` |
| Saldo corrido | `running_balance` |

## Value Objects (dominio)

### Currency
- `code`: ISO 4217 (3 letras mayúsculas), `exponent`: decimales permitidos (COP=2, USD=2).
- Solo monedas de la tabla soportada; otra → `UnsupportedCurrencyError`.

### Money
- `amount: Decimal`, `currency: Currency`. Inmutable.
- Operaciones `+`/`-` solo entre la misma moneda; si no → `CurrencyMismatchError`.
- `from_minor(int, currency)` / `to_minor() -> int`; un monto con más decimales que
  `exponent` → `InvalidAmountError` (no se redondea silenciosamente).
- Montos **ingresados** (saldo inicial, transacciones, transferencias): |amount| ≤
  999.999.999.999,99; si no → `AmountOutOfRangeError` (422). Los valores **derivados** (saldos,
  totales, saldo corrido) son sumas exactas sin tope: pueden superar ese límite y siempre se
  pueden leer (`BalanceString` en el contrato, hasta 18 dígitos enteros).
- Política de redondeo: esta feature nunca redondea (rechaza). Si una feature futura necesita
  redondear, MUST usar una única función `Money.quantize()` con `ROUND_HALF_EVEN` (ADR 0001).

## Entities

### User
| Campo | Tipo | Reglas |
|---|---|---|
| id | UUID | PK |
| email | string | único (case-insensitive), formato válido |
| password_hash | string | Argon2id; nunca se expone ni se registra en logs |
| timezone | string | IANA válida, opcional al registrarse, default `America/Bogota` |
| created_at | timestamp | |

### Session
| Campo | Tipo | Reglas |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK → User |
| token_hash | string | SHA-256 del token; único |
| csrf_token | string | |
| expires_at | timestamp | deslizante, 14 días |
| created_at | timestamp | |

### Account
| Campo | Tipo | Reglas |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK → User |
| name | string(1–60) | trim; único por usuario entre cuentas activas, case-insensitive (FR-002) |
| type | enum | `savings`, `checking`, `cash`, `credit_card`, `digital_wallet`, `other` |
| currency | char(3) | soportada; inmutable si tiene transacciones (FR-003) |
| initial_balance_minor | bigint | default 0; puede ser negativo (tarjeta de crédito) |
| status | enum | `active`, `archived` |
| created_at | timestamp | |

Derivado: `balance = initial_balance + Σ signed_amount` (FR-011).

**Estados**: `active ⇄ archived` (FR-004). `archived` rechaza transacciones nuevas
(`AccountArchivedError`). No hay eliminación de cuentas; solo archivado.

### Category
| Campo | Tipo | Reglas |
|---|---|---|
| id | UUID | PK |
| user_id | UUID? | null = categoría del sistema (FR-009) |
| name | string(1–40) | único por (user_id, kind), case-insensitive, incluye las del sistema |
| kind | enum | `income`, `expense` |

### Transaction (append-only)
| Campo | Tipo | Reglas |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK → User (redundante para aislamiento por usuario) |
| account_id | UUID | FK → Account; cuenta activa al crear |
| kind | enum | `income`, `expense`, `transfer_in`, `transfer_out`, `reversal` |
| amount_minor | bigint | > 0 (magnitud) |
| signed_amount_minor | bigint | `+amount` para income/transfer_in, `−amount` para expense/transfer_out, opuesto del original en reversal |
| currency | char(3) | = moneda de la cuenta |
| transaction_date | date | ≤ hoy en tz del usuario (FR-007); reversal = fecha del original |
| recorded_at | timestamp | asignado por el sistema |
| description | string(0–200) | requerido si no hay categoría (income/expense) |
| category_id | UUID? | solo income/expense; `category.kind` = `kind` |
| transfer_id | UUID? | FK → Transfer; obligatorio en transfer_in/out |
| reverses_id | UUID? | FK → Transaction; obligatorio en reversal; UNIQUE |

**Invariantes**:
- No hay UPDATE ni DELETE (FR-008).
- `reversal` no puede anularse; una transacción con reverso está "anulada" (`is_voided` derivado).
- Patas de transferencia solo se anulan anulando la `Transfer` completa.

**Índices**: `(account_id, transaction_date DESC, recorded_at DESC, id DESC)`;
`(user_id, transaction_date)`; `UNIQUE(reverses_id)`.

### Transfer
| Campo | Tipo | Reglas |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK → User |
| from_account_id | UUID | ≠ to_account_id |
| to_account_id | UUID | misma moneda que origen (FR-010) |
| amount_minor | bigint | > 0 |
| transaction_date | date | ≤ hoy |
| description | string(0–200) | |
| recorded_at | timestamp | |

Crear = 1 Transfer + 2 Transactions en una sola transacción de DB. Anular = 2 reversals atómicos.

## Relaciones

```text
User 1─* Account 1─* Transaction *─0..1 Category
User 1─* Category (propias)        Transaction 0..1─1 Transaction (reverses)
User 1─* Transfer 1─2 Transaction (transfer_in / transfer_out)
User 1─* Session
```

## Errores de dominio → HTTP

| Error | HTTP |
|---|---|
| Validación (monto ≤ 0, decimales, fecha futura, campos), `AmountOutOfRangeError` | 422 |
| `DuplicateAccountNameError`, `AlreadyVoidedError` | 409 |
| `AccountArchivedError`, `CurrencyMismatchError`, `SameAccountTransferError`, `CurrencyLockedError` | 422 |
| Recurso de otro usuario o inexistente | 404 (no revela existencia) |
| No autenticado / CSRF inválido | 401 / 403 |
