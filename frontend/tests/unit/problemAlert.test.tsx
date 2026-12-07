import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { ApiError, NetworkError } from '../../src/api/client'
import { ProblemAlert } from '../../src/components/ProblemAlert'

// TZ is fixed to America/Bogota in vite.config.ts › test.env: 20:04 UTC = 3:04 p. m.
const AT = new Date('2026-12-06T20:04:00Z')

describe('ProblemAlert (spec 003 FR-002, FR-006)', () => {
  it('shows the message with the reference and the local time', () => {
    const error = new ApiError(
      422,
      { type: 'about:blank', title: 'Account is archived', status: 422 },
      '7K3F-9QXA',
      AT,
    )
    render(<ProblemAlert message="La cuenta está archivada" error={error} />)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('La cuenta está archivada')
    expect(alert).toHaveTextContent(/Código: 7K3F-9QXA · 3:04\sp\.\s?m\./)
  })

  it('explains a network failure and still shows the reference', () => {
    render(<ProblemAlert message={null} error={new NetworkError('ABCD-EFGH', AT)} />)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('No se pudo conectar con el servidor')
    expect(alert).toHaveTextContent('Código: ABCD-EFGH')
  })

  it('renders nothing without a message or error', () => {
    const { container } = render(<ProblemAlert message={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('keeps the plain message when the error has no reference', () => {
    render(<ProblemAlert message="Algo falló" error={new Error('x')} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/^Algo falló$/)
  })

  it('renders the reference as selectable text inside the alert', () => {
    render(<ProblemAlert message="x" error={new NetworkError('ABCD-EFGH', AT)} />)
    const code = screen.getByText('ABCD-EFGH')
    expect(code.tagName).toBe('CODE')
    expect(screen.getByRole('alert')).toContainElement(code)
  })
})
