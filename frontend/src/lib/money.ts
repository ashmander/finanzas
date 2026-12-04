/**
 * Money helpers. Amounts are decimal strings end to end (research.md R1): they are never
 * converted to JS numbers, so there is no floating-point error and no silent rounding.
 */

export const LOCALE = 'es-CO'
const MAX_INTEGER_DIGITS = 12
const MAX_AMOUNT_LABEL = '999.999.999.999,99'

const formatters = new Map<string, Intl.NumberFormat>()

function formatterFor(currency: string, fractionDigits: number): Intl.NumberFormat {
  const key = `${currency}:${fractionDigits}`
  let formatter = formatters.get(key)
  if (!formatter) {
    // Explicit fraction digits: CLDR's default for COP is 0 and Intl would ROUND the value.
    formatter = new Intl.NumberFormat(LOCALE, {
      style: 'currency',
      currency,
      minimumFractionDigits: fractionDigits,
      maximumFractionDigits: fractionDigits,
    })
    formatters.set(key, formatter)
  }
  return formatter
}

/** Format a decimal string exactly as received (the API sends the currency's decimals). */
export function formatMoney(amount: string, currency: string): string {
  const fractionDigits = amount.split('.')[1]?.length ?? 0
  // Intl.NumberFormat accepts decimal strings and formats them without float conversion.
  return formatterFor(currency, fractionDigits).format(amount as Intl.StringNumericLiteral)
}

export function isNegativeAmount(amount: string): boolean {
  return amount.startsWith('-') && /[1-9]/.test(amount)
}

export type AmountParseResult = { ok: true; value: string } | { ok: false; error: string }

export interface AmountParseOptions {
  allowZero?: boolean
  allowNegative?: boolean
}

/**
 * Parse what the user typed into a canonical decimal string for the API.
 * Accepts "," or "." as decimal separator; thousands separators are rejected on purpose
 * ("1.200" is ambiguous in es-CO), so an amount is never misread.
 */
export function parseAmountInput(
  raw: string,
  exponent: number,
  { allowZero = false, allowNegative = false }: AmountParseOptions = {},
): AmountParseResult {
  const input = raw.trim()
  if (input === '') return { ok: false, error: 'Ingresa un monto' }

  const match = /^(-?)(\d+)(?:[.,](\d+))?$/.exec(input)
  if (!match) return { ok: false, error: 'Monto inválido' }
  const [, sign = '', integer = '', fraction = ''] = match
  if (sign && !allowNegative) return { ok: false, error: 'Monto inválido' }

  if (fraction.length > exponent) {
    return {
      ok: false,
      error: exponent === 0 ? 'Esta moneda no admite decimales' : `Máximo ${exponent} decimales`,
    }
  }
  const integerDigits = integer.replace(/^0+(?=\d)/, '')
  if (integerDigits.length > MAX_INTEGER_DIGITS) {
    return { ok: false, error: `El monto máximo es ${MAX_AMOUNT_LABEL}` }
  }

  const isZero = !/[1-9]/.test(integerDigits + fraction)
  if (isZero && !allowZero) return { ok: false, error: 'El monto debe ser mayor que cero' }

  const value = `${isZero ? '' : sign}${integerDigits}${fraction ? `.${fraction}` : ''}`
  return { ok: true, value }
}
