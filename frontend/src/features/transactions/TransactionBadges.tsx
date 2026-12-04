import type { Transaction } from './api'

const KIND_BADGES: Partial<Record<Transaction['kind'], [string, string]>> = {
  reversal: ['Reverso', 'bg-amber-100 text-amber-800'],
  transfer_in: ['Transferencia entrante', 'bg-sky-100 text-sky-800'],
  transfer_out: ['Transferencia saliente', 'bg-sky-100 text-sky-800'],
}

/** Status/kind labels so voided transactions and reversals are told apart (FR-008, SC-005). */
export function TransactionBadges({ transaction }: { transaction: Transaction }) {
  const kind = KIND_BADGES[transaction.kind]
  return (
    <>
      {transaction.is_voided && (
        <span className="rounded bg-slate-200 px-1.5 text-slate-700">Anulada</span>
      )}
      {kind && <span className={`rounded px-1.5 ${kind[1]}`}>{kind[0]}</span>}
    </>
  )
}
