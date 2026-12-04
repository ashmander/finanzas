import { ApiError } from '../../api/client'
import type { Transaction } from './api'

export type TransactionField =
  'account_id' | 'kind' | 'amount' | 'transaction_date' | 'category_id' | 'description'

const FIELDS: readonly string[] = [
  'account_id',
  'kind',
  'amount',
  'transaction_date',
  'category_id',
  'description',
]

export const FUTURE_DATE_MESSAGE = 'La fecha no puede ser futura'
export const DESCRIPTION_REQUIRED_MESSAGE = 'Escribe una descripción o elige una categoría'

/** Spanish messages for the domain errors (problem `type` = /problems/{code}). */
const BY_CODE: Record<string, string> = {
  future_date: FUTURE_DATE_MESSAGE,
  invalid_amount: 'Monto inválido',
  amount_out_of_range: 'El monto máximo es 999.999.999.999,99',
  account_archived: 'La cuenta está archivada',
  category_kind_mismatch: 'La categoría no corresponde al tipo de movimiento',
  invalid_transaction: DESCRIPTION_REQUIRED_MESSAGE,
  not_found: 'No encontrada',
}

/** Map an API error to per-field messages; empty when it is not a field error. */
export function transactionFieldErrors(error: unknown): Partial<Record<TransactionField, string>> {
  if (!(error instanceof ApiError)) return {}
  const code = error.problem?.type.split('/').pop() ?? ''
  const result: Partial<Record<TransactionField, string>> = {}
  for (const [field, message] of Object.entries(error.fieldErrors())) {
    if (FIELDS.includes(field)) result[field as TransactionField] = BY_CODE[code] ?? message
  }
  return result
}

export function voidErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'Este movimiento ya estaba anulado.'
    if (error.problem?.type.endsWith('account_archived')) {
      return 'La cuenta está archivada: reactívala para anular el movimiento.'
    }
  }
  return 'No se pudo anular el movimiento. Inténtalo de nuevo.'
}

const DEFAULT_LABELS: Partial<Record<Transaction['kind'], string>> = {
  transfer_in: 'Transferencia recibida',
  transfer_out: 'Transferencia enviada',
}

export function transactionLabel(tx: Transaction): string {
  return tx.description ?? tx.category?.name ?? DEFAULT_LABELS[tx.kind] ?? 'Movimiento'
}
