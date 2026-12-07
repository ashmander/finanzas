import { ApiError } from '../../api/client'
import type { VoiceDraft, VoiceNotice } from './api'

/** Spanish messages for voice errors (problem `type` = /problems/{code}, research.md R11). */
const BY_CODE: Record<string, string> = {
  audio_too_large: 'La nota es demasiado grande. Graba una nota más corta.',
  audio_too_long: 'La nota dura más de 15 segundos. Graba una nota más corta.',
  audio_empty: 'No se grabó audio. Inténtalo de nuevo.',
  audio_unsupported: 'Tu navegador grabó en un formato que no se puede procesar.',
  audio_unintelligible:
    'No entendimos la nota. Habla más cerca del micrófono e inténtalo de nuevo.',
  rate_limited: 'Grabaste varias notas seguidas. Espera un momento antes de grabar otra.',
  daily_quota_exceeded: 'Llegaste al límite de notas de voz de hoy. Mañana puedes grabar más.',
  voice_provider_error: 'El servicio de voz no está disponible en este momento.',
  voice_disabled: 'El registro por voz no está habilitado.',
  no_active_accounts: 'Primero crea una cuenta para registrar movimientos.',
}

export function voiceErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const code = error.problem?.type.split('/').pop() ?? ''
    const known = BY_CODE[code]
    if (known) return known
    if (error.status === 429) return BY_CODE.rate_limited ?? ''
  }
  return 'No se pudo procesar la nota. Inténtalo de nuevo.'
}

/** spec 003 US5: recordings that are never sent. */
export const NO_VOICE_MESSAGE = 'No escuché nada'
export const NO_VOICE_HINT = 'Habla cerca del micrófono durante al menos un segundo.'
export const LIMIT_REACHED_MESSAGE = 'Llegaste al límite de 15 s'
export const LIMIT_REACHED_HINT =
  '¿Envías lo que grabaste o lo descartas y grabas una nota más corta?'

export const MICROPHONE_DENIED_MESSAGE =
  'Necesitamos permiso del micrófono para grabar. Habilítalo en la configuración del navegador.'
export const MICROPHONE_UNSUPPORTED_MESSAGE =
  'Este navegador no permite grabar audio (requiere HTTPS o localhost).'

export const NOTICE_MESSAGES: Record<VoiceNotice, string> = {
  unsupported_intent: 'Por ahora solo se registran gastos, ingresos y transferencias.',
  multiple_entries: 'La nota describe varios movimientos: graba una nota por movimiento.',
  future_date: 'La fecha es futura: ajústala para poder confirmar.',
  currency_mismatch: 'Las cuentas tienen monedas distintas: no se puede transferir entre ellas.',
  same_account: 'La cuenta de origen y la de destino deben ser distintas.',
  invalid_amount: 'No entendimos el monto: escríbelo a mano.',
}

type MissingField = VoiceDraft['missing_fields'][number]

/** Inline errors for the fields the note did not give (spec US3): highlighted from the start. */
export const MISSING_FIELD_MESSAGES: Record<MissingField, string> = {
  account: 'Elige una cuenta',
  from_account: 'Elige la cuenta de origen',
  to_account: 'Elige la cuenta de destino',
  amount: 'Ingresa un monto',
}

export const MISSING_FIELDS_HINT = 'Completa los campos marcados para poder confirmar.'
