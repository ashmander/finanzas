import { useState } from 'react'
import { Link } from 'react-router'

import { Button } from '../../components/Button'
import { ProblemAlert } from '../../components/ProblemAlert'
import { todayIn } from '../../lib/dates'
import { useDocumentTitle } from '../../lib/useDocumentTitle'
import { useAccounts } from '../accounts/hooks'
import { useSession } from '../auth/hooks'
import type { VoiceDraftResult } from './api'
import { useInterpretVoice, useVoiceQuota } from './hooks'
import {
  MICROPHONE_DENIED_MESSAGE,
  MICROPHONE_UNSUPPORTED_MESSAGE,
  NOTICE_MESSAGES,
  voiceErrorMessage,
} from './messages'
import { useRecorder } from './useRecorder'
import { VoiceDraftForm } from './VoiceDraftForm'

/** Record a voice note → review the draft → confirm (spec 002 US1). */
export function VoiceRecorderPage() {
  useDocumentTitle('Registrar por voz')
  const { data: session } = useSession()
  const accountsQuery = useAccounts('active')
  const quotaQuery = useVoiceQuota()
  const interpretMutation = useInterpretVoice()
  const [result, setResult] = useState<VoiceDraftResult | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const { state, start, stop } = useRecorder((note) => {
    interpretMutation.mutate(note, { onSuccess: setResult })
  })

  const today = session ? todayIn(session.user.timezone) : ''
  const recording = state.status === 'recording'
  const errorMessage =
    state.status === 'error'
      ? state.reason === 'denied'
        ? MICROPHONE_DENIED_MESSAGE
        : MICROPHONE_UNSUPPORTED_MESSAGE
      : interpretMutation.isError
        ? voiceErrorMessage(interpretMutation.error)
        : null
  const reset = () => {
    setResult(null)
    interpretMutation.reset()
  }
  const quota = quotaQuery.data
  const showForm = result !== null && result.draft.kind !== null && accountsQuery.data && today

  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-slate-900">Registrar por voz</h1>
      <p className="text-sm text-slate-600">
        Di algo como «ayer gasté 20 mil en taxi con Bancolombia». Revisarás el movimiento antes de
        guardarlo.
      </p>
      {quota && (
        <p className="text-sm text-slate-600">Te quedan {quota.remaining} notas de voz hoy</p>
      )}

      {!result && (
        <div className="flex items-center gap-4">
          {recording ? (
            <Button variant="danger" onClick={stop}>
              Detener
            </Button>
          ) : (
            <Button
              onClick={() => {
                setStatus(null)
                interpretMutation.reset()
                void start()
              }}
              loading={interpretMutation.isPending}
              disabled={quota?.remaining === 0}
            >
              Grabar
            </Button>
          )}
          <p aria-live="polite" className="text-sm text-slate-700">
            {recording && `Quedan ${state.secondsLeft} s`}
            {interpretMutation.isPending && 'Procesando la nota…'}
          </p>
        </div>
      )}

      {errorMessage && (
        <div className="flex flex-col gap-2">
          <ProblemAlert
            message={errorMessage}
            error={state.status === 'error' ? null : interpretMutation.error}
          />
          <Link
            to="/transactions/new"
            className="text-sm font-medium text-emerald-700 hover:underline"
          >
            Registrar a mano
          </Link>
        </div>
      )}

      {result && !showForm && (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-slate-600">
            Entendí: <q className="text-slate-900">{result.transcript}</q>
          </p>
          <p role="alert" className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
            {NOTICE_MESSAGES[result.draft.notices[0] ?? 'unsupported_intent']}
          </p>
          <div>
            <Button variant="secondary" onClick={reset}>
              Grabar otra nota
            </Button>
          </div>
        </div>
      )}

      {showForm && (
        <VoiceDraftForm
          key={`${result.transcript}-${String(result.quota.used)}`}
          result={result}
          accounts={accountsQuery.data}
          today={today}
          onConfirmed={(message) => {
            reset()
            setStatus(message)
          }}
          onDiscard={reset}
        />
      )}

      {status && (
        <p role="status" className="text-sm text-emerald-700">
          {status}
        </p>
      )}
    </section>
  )
}
