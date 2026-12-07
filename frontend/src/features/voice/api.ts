import { api, unwrap, type Schemas } from '../../api/client'

export type VoiceDraftResult = Schemas['VoiceDraftResultOut']
export type VoiceDraft = Schemas['VoiceDraftOut']
export type VoiceQuota = Schemas['VoiceQuotaOut']
export type VoiceNotice = Schemas['VoiceNotice']

export interface VoiceNote {
  audio: Blob
  durationMs: number
}

const EXTENSIONS: Record<string, string> = {
  'audio/webm': 'webm',
  'audio/mp4': 'm4a',
  'audio/ogg': 'ogg',
}

export function fetchVoiceQuota(): Promise<VoiceQuota> {
  return unwrap(api.GET('/api/v1/voice-drafts/quota'))
}

/** Send the note as multipart/form-data (the CSRF header is added by the client). */
export function interpretVoiceNote({ audio, durationMs }: VoiceNote): Promise<VoiceDraftResult> {
  const baseType = audio.type.split(';')[0] ?? ''
  const form = new FormData()
  form.append('audio', audio, `note.${EXTENSIONS[baseType] ?? 'webm'}`)
  form.append('duration_ms', String(Math.max(1, Math.round(durationMs))))
  return unwrap(
    api.POST('/api/v1/voice-drafts', {
      // The typed body is only for the generated signature; the FormData is what is sent.
      body: { audio: '', duration_ms: durationMs },
      bodySerializer: () => form,
    }),
  )
}
