# ADR 0002: Saldos derivados y transacciones append-only

- **Estado**: Aceptado
- **Fecha**: 2026-12-02
- **Feature**: [001-account-transactions](../../specs/001-account-transactions/research.md) (R2, R3, R4)

## Contexto

FR-011 exige que el saldo sea siempre saldo inicial + movimientos, sin diferencias. FR-008 exige
que las transacciones no se editen ni se borren y que las correcciones sean trazables (SC-005).
Dos registros simultáneos sobre la misma cuenta deben dejar el saldo correcto.

## Decisión

- **No se guarda ningún saldo.** `saldo = initial_balance + Σ signed_amount` se calcula con una
  consulta agregada. Cada transacción guarda `signed_amount` (positivo entra, negativo sale).
- **Saldo corrido** del historial con `SUM() OVER (ORDER BY transaction_date, recorded_at, id)`
  sobre **todo** el historial de la cuenta; los filtros por fecha y la paginación se aplican
  después, así el saldo corrido es correcto en cualquier página o período.
- **Orden del historial**: por fecha de transacción (no de registro); desempate por
  `recorded_at` e `id`, que también es la clave del cursor de paginación (keyset).
- **Append-only**: los repositorios de transacciones no tienen `update` ni `delete`. Anular crea
  un `reversal` con el `signed_amount` opuesto, la misma fecha del original y `reverses_id`;
  `UNIQUE(reverses_id)` impide anular dos veces aunque lleguen dos peticiones a la vez.
  "Anulada" se deriva de la existencia del reverso.
- **Transferencias**: una fila `transfers` y dos patas (`transfer_out`, `transfer_in`) en la misma
  transacción de base de datos; anular revierte ambas patas atómicamente. Una pata no se anula
  sola.

## Consecuencias

- El saldo es reproducible desde los datos y no hay condiciones de carrera al registrar
  (test de concurrencia con 8 hilos).
- Rendimiento: con 5.000 transacciones por cuenta, resumen e historial responden muy por debajo
  de 1 s (SC-003, `tests/perf`). Si el volumen crece mucho, la siguiente opción es agregar
  snapshots periódicos de saldo (nuevo ADR), no cachear el saldo en `accounts`.
- Corregir un error deja rastro visible (original anulado + reverso) por diseño.
- Cambiar el saldo inicial no está soportado: reescribiría la historia sin registro.
