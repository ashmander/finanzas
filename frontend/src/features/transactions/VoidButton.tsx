import { ConfirmAction } from '../../components/ConfirmAction'
import { useVoidTransfer } from '../transfers/hooks'
import type { Transaction } from './api'
import { useVoidTransaction } from './hooks'
import { voidErrorMessage } from './messages'

interface VoidButtonProps {
  transaction: Pick<Transaction, 'id' | 'kind' | 'is_voided' | 'transfer_id'>
  onVoided?: (reversal: Transaction) => void
}

/**
 * Void an income/expense, or the whole transfer when given one of its legs (a leg is never
 * voided alone). Hidden for reversals and already voided transactions.
 */
export function VoidButton({ transaction, onVoided }: VoidButtonProps) {
  const voidTransaction = useVoidTransaction()
  const voidTransfer = useVoidTransfer()

  if (transaction.kind === 'reversal' || transaction.is_voided) return null
  const transferId = transaction.transfer_id
  const mutation = transferId ? voidTransfer : voidTransaction

  return (
    <ConfirmAction
      label={transferId ? 'Anular transferencia' : 'Anular'}
      question={transferId ? '¿Anular la transferencia completa?' : '¿Anular este movimiento?'}
      pending={mutation.isPending}
      error={mutation.isError ? voidErrorMessage(mutation.error) : null}
      onOpen={() => {
        mutation.reset()
      }}
      onConfirm={(close) => {
        if (transferId) {
          voidTransfer.mutate(transferId, { onSettled: close })
          return
        }
        voidTransaction.mutate(transaction.id, {
          onSuccess: (reversal) => {
            close()
            onVoided?.(reversal)
          },
          onError: close,
        })
      }}
    />
  )
}
