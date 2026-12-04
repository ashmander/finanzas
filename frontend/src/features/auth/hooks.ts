import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

import { onUnauthorized } from '../../api/client'
import {
  fetchSession,
  login,
  logout,
  register,
  sessionQueryKey,
  type Credentials,
  type Registration,
  type SessionInfo,
} from './api'

export function useSession() {
  return useQuery({ queryKey: sessionQueryKey, queryFn: fetchSession, staleTime: Infinity })
}

/** Drop the cached session whenever the API reports it expired. */
export function useSessionExpiry() {
  const queryClient = useQueryClient()
  useEffect(
    () =>
      onUnauthorized(() => {
        queryClient.setQueryData(sessionQueryKey, null)
      }),
    [queryClient],
  )
}

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (credentials: Credentials) => login(credentials),
    onSuccess: (session: SessionInfo) => {
      queryClient.setQueryData(sessionQueryKey, session)
    },
  })
}

export function useRegister() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (registration: Registration) => {
      await register(registration)
      return login({ email: registration.email, password: registration.password })
    },
    onSuccess: (session: SessionInfo) => {
      queryClient.setQueryData(sessionQueryKey, session)
    },
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: logout,
    onSettled: () => {
      queryClient.clear()
      queryClient.setQueryData(sessionQueryKey, null)
    },
  })
}
