import { ApiError } from '../../api/client'
import { FUTURE_DATE_MESSAGE } from '../transactions/messages'

export type TransferField =
  'from_account_id' | 'to_account_id' | 'amount' | 'transaction_date' | 'description'

const FIELDS: readonly string[] = [
  'from_account_id',
  'to_account_id',
  'amount',
  'transaction_date',
  'description',
]

export const SOURCE_REQUIRED_MESSAGE = 'Elige la cuenta origen'
export const DESTINATION_REQUIRED_MESSAGE = 'Elige la cuenta destino'

/** Spanish messages for transfer errors (problem `type` = /problems/{code}). */
const BY_CODE: Record<string, string> = {
  same_account_transfer: 'Elige una cuenta distinta al origen',
  currency_mismatch: 'Las cuentas deben tener la misma moneda',
  account_archived: 'La cuenta está archivada',
  future_date: FUTURE_DATE_MESSAGE,
  invalid_amount: 'Monto inválido',
  amount_out_of_range: 'El monto máximo es 999.999.999.999,99',
  not_found: 'No encontrada',
}

/** Map an API error to per-field messages; empty when it is not a field error. */
export function transferFieldErrors(error: unknown): Partial<Record<TransferField, string>> {
  if (!(error instanceof ApiError)) return {}
  const code = error.problem?.type.split('/').pop() ?? ''
  const result: Partial<Record<TransferField, string>> = {}
  for (const [field, message] of Object.entries(error.fieldErrors())) {
    if (FIELDS.includes(field)) result[field as TransferField] = BY_CODE[code] ?? message
  }
  return result
}
