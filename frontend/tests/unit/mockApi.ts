import { vi } from 'vitest'

export interface RecordedRequest {
  method: string
  path: string
  query: URLSearchParams
  headers: Headers
  body: unknown
}

type Handler = (req: RecordedRequest) => Response | Promise<Response>

export function json(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export function problem(
  status: number,
  title: string,
  errors?: { field: string; message: string }[],
  type = 'about:blank',
) {
  return new Response(JSON.stringify({ type, title, status, errors }), {
    status,
    headers: { 'Content-Type': 'application/problem+json' },
  })
}

/**
 * Replace global fetch with a router keyed by "METHOD /path" (path without /api/v1).
 * Unmatched requests fail the test loudly. Returns the list of recorded requests.
 */
export function mockApi(routes: Record<string, Handler>): RecordedRequest[] {
  const calls: RecordedRequest[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const path = url.pathname.replace(/^\/api\/v1/, '')
      const text = await input.text()
      const req: RecordedRequest = {
        method: input.method,
        path,
        query: url.searchParams,
        headers: input.headers,
        body: text ? (JSON.parse(text) as unknown) : undefined,
      }
      calls.push(req)
      const handler = routes[`${req.method} ${path}`]
      if (!handler) throw new Error(`Unexpected request: ${req.method} ${path}`)
      return handler(req)
    }),
  )
  return calls
}

export const USER = {
  id: '0193a000-0000-7000-8000-000000000001',
  email: 'ana@example.com',
  timezone: 'America/Bogota',
}
export const SESSION = { user: USER, csrf_token: 'csrf-123' }
