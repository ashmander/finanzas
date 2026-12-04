import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  archiveAccount,
  createAccount,
  fetchAccount,
  fetchAccounts,
  fetchCurrencies,
  unarchiveAccount,
  updateAccount,
  type AccountCreate,
  type AccountStatusFilter,
  type AccountUpdate,
} from './api'

export const accountsQueryKey = ['accounts'] as const

export function useAccounts(status: AccountStatusFilter) {
  return useQuery({ queryKey: [...accountsQueryKey, status], queryFn: () => fetchAccounts(status) })
}

export function useAccount(id: string) {
  return useQuery({
    queryKey: [...accountsQueryKey, 'detail', id],
    queryFn: () => fetchAccount(id),
  })
}

export function useCurrencies() {
  return useQuery({ queryKey: ['currencies'], queryFn: fetchCurrencies, staleTime: Infinity })
}

function useAccountMutation<TVariables>(mutationFn: (variables: TVariables) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: accountsQueryKey }),
        queryClient.invalidateQueries({ queryKey: ['summary'] }),
      ]),
  })
}

export function useCreateAccount() {
  return useAccountMutation((body: AccountCreate) => createAccount(body))
}

export function useUpdateAccount() {
  return useAccountMutation(({ id, body }: { id: string; body: AccountUpdate }) =>
    updateAccount(id, body),
  )
}

export function useArchiveAccount() {
  return useAccountMutation((id: string) => archiveAccount(id))
}

export function useUnarchiveAccount() {
  return useAccountMutation((id: string) => unarchiveAccount(id))
}
