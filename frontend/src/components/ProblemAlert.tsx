import { NetworkError, isReportable } from '../api/client'

interface ProblemAlertProps {
  message: string | null | undefined
  /** The error behind the message: adds its operation reference and time (spec 003 FR-002). */
  error?: unknown
}

export const NETWORK_ERROR_MESSAGE =
  'No se pudo conectar con el servidor. Es posible que la operación no se haya guardado.'

const timeFormatter = new Intl.DateTimeFormat('es-CO', { hour: 'numeric', minute: '2-digit' })

/**
 * Error banner announced to assistive technologies. With a reportable error it also shows the
 * operation reference, even when the message is already shown next to a field (SC-002).
 * Renders nothing without a message or a reference.
 */
export function ProblemAlert({ message, error }: ProblemAlertProps) {
  const reportable = isReportable(error) ? error : null
  const text = message ?? (error instanceof NetworkError ? NETWORK_ERROR_MESSAGE : null)
  if (!text && !reportable?.reference) return null
  return (
    <div
      role="alert"
      className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
    >
      {error instanceof NetworkError && message ? <p>{NETWORK_ERROR_MESSAGE}</p> : null}
      {text && <p>{text}</p>}
      {reportable?.reference && (
        <p className="mt-1 text-xs text-red-700">
          Código: <code className="select-all font-mono">{reportable.reference}</code> ·{' '}
          {timeFormatter.format(reportable.occurredAt)}
        </p>
      )}
    </div>
  )
}
