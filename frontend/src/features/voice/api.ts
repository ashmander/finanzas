import { api, unwrap, type Schemas } from '../../api/client'
import type { CorrectableField } from './corrections'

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

export interface VoiceOutcome {
  noteId: string
  outcome: 'confirmed' | 'discarded'
  correctedFields: CorrectableField[]
}

/** Telemetry only (spec 003 FR-012): which fields were corrected, never their values. */
export async function recordVoiceOutcome({
  noteId,
  outcome,
  correctedFields,
}: VoiceOutcome): Promise<void> {
  await unwrap(
    api.POST('/api/v1/voice-drafts/{note_id}/outcome', {
      params: { path: { note_id: noteId } },
      body: { outcome, corrected_fields: correctedFields },
    }),
  )
}
