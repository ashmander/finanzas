import { useLedgerMutation } from '../transactions/hooks'
import { createTransfer, voidTransfer, type TransferCreate } from './api'

export function useCreateTransfer() {
  return useLedgerMutation((body: TransferCreate) => createTransfer(body))
}

export function useVoidTransfer() {
  return useLedgerMutation((id: string) => voidTransfer(id))
}
