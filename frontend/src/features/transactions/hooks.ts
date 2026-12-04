import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { accountsQueryKey } from '../accounts/hooks'
import {
  createCategory,
  fetchCategories,
  recordTransaction,
  voidTransaction,
  type Category,
  type CategoryKind,
  type TransactionCreate,
} from './api'

export const categoriesQueryKey = ['categories'] as const

export function useCategories() {
  return useQuery({ queryKey: categoriesQueryKey, queryFn: fetchCategories, staleTime: 60_000 })
}

export function useCreateCategory() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { name: string; kind: CategoryKind }) => createCategory(body),
    onSuccess: (created) => {
      // Add it right away so the select can show it before the refetch completes.
      queryClient.setQueryData<Category[]>(categoriesQueryKey, (old = []) => [...old, created])
      void queryClient.invalidateQueries({ queryKey: categoriesQueryKey })
    },
  })
}

/** Balances are derived from transactions: refresh accounts after any ledger change. */
function useLedgerMutation<TVariables, TResult>(
  mutationFn: (variables: TVariables) => Promise<TResult>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: accountsQueryKey }),
  })
}

export function useRecordTransaction() {
  return useLedgerMutation((body: TransactionCreate) => recordTransaction(body))
}

export function useVoidTransaction() {
  return useLedgerMutation((id: string) => voidTransaction(id))
}
