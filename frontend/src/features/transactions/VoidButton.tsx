import { useState } from 'react'

import { Button } from '../../components/Button'
import { ProblemAlert } from '../../components/ProblemAlert'
import type { Transaction } from './api'
import { useVoidTransaction } from './hooks'
import { voidErrorMessage } from './messages'

interface VoidButtonProps {
  transaction: Pick<Transaction, 'id' | 'kind' | 'is_voided' | 'transfer_id'>
  onVoided?: (reversal: Transaction) => void
}

/** "Anular" with an inline confirmation (no browser dialog). Hidden when not voidable. */
export function VoidButton({ transaction, onVoided }: VoidButtonProps) {
  const [confirming, setConfirming] = useState(false)
  const voidMutation = useVoidTransaction()

  const voidable =
    transaction.kind !== 'reversal' && !transaction.is_voided && transaction.transfer_id === null
  if (!voidable) return null

  const error = voidMutation.isError ? voidErrorMessage(voidMutation.error) : null

  return (
    <span className="flex flex-col items-end gap-1">
      {confirming ? (
        <span className="flex flex-wrap items-center justify-end gap-2 text-sm">
          <span>¿Anular este movimiento?</span>
          <Button
            variant="danger"
            loading={voidMutation.isPending}
            onClick={() => {
              voidMutation.mutate(transaction.id, {
                onSuccess: (reversal) => {
                  setConfirming(false)
                  onVoided?.(reversal)
                },
                onError: () => {
                  setConfirming(false)
                },
              })
            }}
          >
            Sí, anular
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              setConfirming(false)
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
            setConfirming(true)
          }}
        >
          Anular
        </Button>
      )}
      <ProblemAlert message={error} />
    </span>
  )
}
