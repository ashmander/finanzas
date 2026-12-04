import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { accountsQueryKey } from '../accounts/hooks'
import {
  createCategory,
  fetchBalanceAsOf,
  fetchCategories,
  fetchLedger,
  recordTransaction,
  voidTransaction,
  type Category,
  type CategoryKind,
  type LedgerFilter,
  type TransactionCreate,
} from './api'

export const categoriesQueryKey = ['categories'] as const
export const ledgerQueryKey = ['ledger'] as const
const balanceAsOfQueryKey = ['balance-as-of'] as const

/** Everything derived from transactions; refreshed after any ledger change. */
const DERIVED_KEYS = [accountsQueryKey, ['summary'], ledgerQueryKey, balanceAsOfQueryKey] as const

export function useLedger(accountId: string, filter: LedgerFilter) {
  return useInfiniteQuery({
    queryKey: [...ledgerQueryKey, accountId, filter.from ?? null, filter.to ?? null],
    queryFn: ({ pageParam }) => fetchLedger(accountId, filter, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  })
}

export function useBalanceAsOf(accountId: string, asOf: string | null) {
  return useQuery({
    queryKey: [...balanceAsOfQueryKey, accountId, asOf],
    queryFn: () => fetchBalanceAsOf(accountId, asOf ?? ''),
    enabled: asOf !== null,
  })
}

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

/** Balances are derived from transactions: refresh them after any ledger change. */
export function useLedgerMutation<TVariables, TResult>(
  mutationFn: (variables: TVariables) => Promise<TResult>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () =>
      Promise.all(DERIVED_KEYS.map((queryKey) => queryClient.invalidateQueries({ queryKey }))),
  })
}

export function useRecordTransaction() {
  return useLedgerMutation((body: TransactionCreate) => recordTransaction(body))
}

export function useVoidTransaction() {
  return useLedgerMutation((id: string) => voidTransaction(id))
}
