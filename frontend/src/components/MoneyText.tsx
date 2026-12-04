import { formatMoney, isNegativeAmount } from '../lib/money'

interface MoneyTextProps {
  amount: string
  currency: string
  className?: string
}

/** Formatted amount; negatives are highlighted (spec.md › Edge Cases: saldo negativo). */
export function MoneyText({ amount, currency, className = '' }: MoneyTextProps) {
  const negative = isNegativeAmount(amount)
  return (
    <span
      className={`tabular-nums ${negative ? 'text-red-700' : ''} ${className}`}
      data-negative={negative || undefined}
    >
      {formatMoney(amount, currency)}
    </span>
  )
}
