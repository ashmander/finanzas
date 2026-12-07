import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, NetworkError } from '../../api/client'
import {
  fetchVoiceQuota,
  interpretVoiceNote,
  recordVoiceOutcome,
  type VoiceNote,
  type VoiceQuota,
} from './api'

export const voiceQuotaQueryKey = ['voice-quota'] as const

export function useVoiceQuota() {
  return useQuery({ queryKey: voiceQuotaQueryKey, queryFn: fetchVoiceQuota })
}

/** Interpret a note; the response carries the updated quota, so no refetch is needed. */
export function useInterpretVoice() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (note: VoiceNote) => interpretVoiceNote(note),
    onSuccess: (result) => {
      queryClient.setQueryData<VoiceQuota>(voiceQuotaQueryKey, result.quota)
    },
    onError: () => {
      // Unintelligible notes also count: refresh from the server.
      void queryClient.invalidateQueries({ queryKey: voiceQuotaQueryKey })
    },
  })
}

/**
 * Report a draft outcome without ever bothering the user (spec 003 R7): one retry when it may
 * succeed later (network or 5xx), then only a console warning.
 */
export function useRecordVoiceOutcome() {
  return useMutation({
    mutationFn: recordVoiceOutcome,
    retry: (failureCount, error) =>
      failureCount < 1 &&
      (error instanceof NetworkError || (error instanceof ApiError && error.status >= 500)),
    retryDelay: 1000,
    onError: (error) => {
      console.warn('No se pudo registrar el resultado del borrador de voz', error)
    },
  })
}
