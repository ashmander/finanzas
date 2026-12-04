# ADR 0001: Representación del dinero y política de redondeo

- **Estado**: Aceptado
- **Fecha**: 2026-12-02
- **Feature**: [001-account-transactions](../../specs/001-account-transactions/research.md) (R1)

## Contexto

La constitución (Principio I) exige exactitud al centavo, moneda explícita en todo monto y
cero redondeos silenciosos. SQLite no tiene un tipo decimal exacto y `number` en JSON/JS pierde
precisión con decimales y por encima de 2^53.

## Decisión

- **Base de datos**: montos como `BIGINT` en unidades menores (`*_minor`) junto a la moneda
  ISO 4217 (`CHAR(3)`). Ej.: 25.500,00 COP → `2550000`.
- **Dominio**: value object inmutable `Money(amount: Decimal, currency: Currency)`
  (`backend/src/finanzas/domain/money.py`). Solo suma/resta entre la misma moneda; mezclar
  monedas lanza `CurrencyMismatchError`. El exponente de cada moneda viene de una tabla ISO 4217
  embebida (COP=2, USD=2, EUR=2, MXN=2, JPY=0).
- **API**: montos como **string decimal** (`"25500.00"`) acompañados de `currency`. Nunca números
  JSON.
- **Frontend**: los montos siguen siendo strings; se formatean con `Intl.NumberFormat('es-CO')`
  pasando el string (sin convertir a `number`) y se parsean sin aritmética de punto flotante
  (`frontend/src/lib/money.ts`).
- **Rango**: cada monto **ingresado** cumple |monto| ≤ 999.999.999.999,99; fuera de rango →
  `AmountOutOfRangeError` (422). Los saldos y totales son sumas exactas sin tope (pueden superar
  ese valor y siempre se pueden leer); en la API usan `BalanceString`.

### Política de redondeo

Esta versión **nunca redondea**: un monto con más decimales que el exponente de su moneda se
**rechaza** (`InvalidAmountError`, 422). Ejemplo: `"10.001"` en COP es un error, no `10.00`.

Si una feature futura necesita redondear (p. ej. conversión de monedas o intereses), MUST hacerlo
con una única función `Money.quantize()` que use `ROUND_HALF_EVEN` (redondeo bancario), con un
ADR nuevo que justifique dónde se permite. Ningún otro punto del código puede redondear.

## Consecuencias

- Sumas exactas y portables entre SQLite y PostgreSQL; verificado por el test de propiedades de
  SC-002 (10.000 transacciones, saldo == suma manual exacta).
- Las conversiones minor ↔ Decimal están centralizadas en `Money.from_minor`/`to_minor`.
- Agregar una moneda requiere incluirla en la tabla soportada (y su exponente).
- El usuario debe escribir montos sin separador de miles (`1.200` es ambiguo en es-CO); se
  acepta coma o punto como separador decimal.
