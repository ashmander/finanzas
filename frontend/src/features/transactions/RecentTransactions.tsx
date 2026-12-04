import { MoneyText } from '../../components/MoneyText'
import type { Transaction } from './api'
import { transactionLabel } from './messages'
import { TransactionBadges } from './TransactionBadges'
import { VoidButton } from './VoidButton'

interface RecentTransactionsProps {
  items: Transaction[]
  onVoided: (original: Transaction, reversal: Transaction) => void
}

/** Transactions recorded in this visit, with void; the full history is per account. */
export function RecentTransactions({ items, onVoided }: RecentTransactionsProps) {
  if (items.length === 0) return null

  return (
    <section aria-labelledby="recent-title" className="flex flex-col gap-2">
      <h2 id="recent-title" className="text-lg font-semibold text-slate-900">
        Registrados ahora
      </h2>
      <ul
        aria-labelledby="recent-title"
        className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white"
      >
        {items.map((tx) => (
          <li
            key={tx.id}
            data-transaction-id={tx.id}
            className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
          >
            <div className="flex flex-col">
              <span className={`font-medium ${tx.is_voided ? 'text-slate-500 line-through' : ''}`}>
                {transactionLabel(tx)}
              </span>
              <span className="flex gap-2 text-xs text-slate-500">
                <span>{tx.transaction_date}</span>
                {tx.category && tx.description && <span>{tx.category.name}</span>}
                <TransactionBadges transaction={tx} />
              </span>
            </div>
            <div className="flex items-center gap-3">
              <MoneyText amount={tx.signed_amount} currency={tx.currency} className="font-medium" />
              <VoidButton
                transaction={tx}
                onVoided={(reversal) => {
                  onVoided(tx, reversal)
                }}
              />
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
