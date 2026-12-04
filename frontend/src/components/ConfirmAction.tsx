import { useState } from 'react'

import { Button } from './Button'
import { ProblemAlert } from './ProblemAlert'

interface ConfirmActionProps {
  label: string
  question: string
  pending: boolean
  error: string | null
  /** Run the action; call `close` when it finishes (success or failure). */
  onConfirm: (close: () => void) => void
  onOpen?: () => void
}

/** A destructive action with an inline confirmation step (no browser dialogs). */
export function ConfirmAction({
  label,
  question,
  pending,
  error,
  onConfirm,
  onOpen,
}: ConfirmActionProps) {
  const [confirming, setConfirming] = useState(false)
  const close = () => {
    setConfirming(false)
  }

  return (
    <span className="flex flex-col items-end gap-1">
      {confirming ? (
        <span className="flex flex-wrap items-center justify-end gap-2 text-sm">
          <span>{question}</span>
          <Button
            variant="danger"
            loading={pending}
            onClick={() => {
              onConfirm(close)
            }}
          >
            Sí, anular
          </Button>
          <Button variant="secondary" onClick={close}>
            Cancelar
          </Button>
        </span>
      ) : (
        <Button
          variant="secondary"
          onClick={() => {
            onOpen?.()
            setConfirming(true)
          }}
        >
          {label}
        </Button>
      )}
      <ProblemAlert message={error} />
    </span>
  )
}
