import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { fetchVoiceQuota, interpretVoiceNote, type VoiceNote, type VoiceQuota } from './api'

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
