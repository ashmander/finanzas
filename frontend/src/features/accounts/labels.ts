import type { AccountType } from './api'

export const ACCOUNT_TYPE_LABELS: Record<AccountType, string> = {
  savings: 'Ahorros',
  checking: 'Corriente',
  cash: 'Efectivo',
  credit_card: 'Tarjeta de crédito',
  digital_wallet: 'Billetera digital',
  other: 'Otra',
}

export const ACCOUNT_TYPES = Object.keys(ACCOUNT_TYPE_LABELS) as AccountType[]

export const DUPLICATE_NAME_MESSAGE = 'Ya tienes una cuenta activa con ese nombre'
export const CURRENCY_LOCKED_MESSAGE =
  'La moneda no se puede cambiar porque la cuenta tiene movimientos.'
