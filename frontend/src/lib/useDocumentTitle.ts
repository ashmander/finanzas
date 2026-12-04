import { useEffect } from 'react'

const APP_NAME = 'Finanzas'

/** Page title "<page> · Finanzas", so each screen is announced and findable in tabs. */
export function useDocumentTitle(title: string | undefined): void {
  useEffect(() => {
    document.title = title ? `${title} · ${APP_NAME}` : APP_NAME
  }, [title])
}
