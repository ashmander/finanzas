import { useState } from 'react'

import { Button } from '../../components/Button'
import { MoneyText } from '../../components/MoneyText'
import { ProblemAlert } from '../../components/ProblemAlert'
import type { Transaction } from './api'
import { useVoidTransaction } from './hooks'
import { voidErrorMessage } from './messages'

interface RecentTransactionsProps {
  items: Transaction[]
  onVoided: (original: Transaction, reversal: Transaction) => void
}

function label(tx: Transaction): string {
  return tx.description ?? tx.category?.name ?? 'Movimiento'
}

/** Transactions recorded in this visit, with void (the full history arrives with US3). */
export function RecentTransactions({ items, onVoided }: RecentTransactionsProps) {
  const [confirming, setConfirming] = useState<string | null>(null)
  const voidMutation = useVoidTransaction()

  if (items.length === 0) return null

  const confirmVoid = (tx: Transaction) => {
    voidMutation.mutate(tx.id, {
      onSuccess: (reversal) => {
        setConfirming(null)
        onVoided(tx, reversal)
      },
      onError: () => {
        setConfirming(null)
      },
    })
  }

  return (
    <section aria-labelledby="recent-title" className="flex flex-col gap-2">
      <h2 id="recent-title" className="text-lg font-semibold text-slate-900">
        Registrados ahora
      </h2>
      <ProblemAlert message={voidMutation.isError ? voidErrorMessage(voidMutation.error) : null} />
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
                {label(tx)}
              </span>
              <span className="flex gap-2 text-xs text-slate-500">
                <span>{tx.transaction_date}</span>
                {tx.category && tx.description && <span>{tx.category.name}</span>}
                {tx.is_voided && (
                  <span className="rounded bg-slate-200 px-1.5 text-slate-700">Anulada</span>
                )}
                {tx.kind === 'reversal' && (
                  <span className="rounded bg-amber-100 px-1.5 text-amber-800">Reverso</span>
                )}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <MoneyText amount={tx.signed_amount} currency={tx.currency} className="font-medium" />
              {tx.kind !== 'reversal' &&
                !tx.is_voided &&
                (confirming === tx.id ? (
                  <span className="flex items-center gap-2 text-sm">
                    <span>¿Anular este movimiento?</span>
                    <Button
                      variant="danger"
                      loading={voidMutation.isPending}
                      onClick={() => {
                        confirmVoid(tx)
                      }}
                    >
                      Sí, anular
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setConfirming(null)
                      }}
                    >
                      Cancelar
                    </Button>
                  </span>
                ) : (
                  <Button
                    variant="secondary"
                    onClick={() => {
                      voidMutation.reset()
                      setConfirming(tx.id)
                    }}
                  >
                    Anular
                  </Button>
                ))}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
