interface ProblemAlertProps {
  message: string | null | undefined
}

/** Error banner announced to assistive technologies. Renders nothing without a message. */
export function ProblemAlert({ message }: ProblemAlertProps) {
  if (!message) return null
  return (
    <div
      role="alert"
      className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
    >
      {message}
    </div>
  )
}
