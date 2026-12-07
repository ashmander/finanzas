import { vi } from 'vitest'

export interface RecordedRequest {
  method: string
  path: string
  query: URLSearchParams
  headers: Headers
  body: unknown
}

export interface MultipartFile {
  filename: string
  contentType: string
  size: number
}

/** Minimal multipart parser (jsdom's Request.formData() rejects its own File objects). */
function parseMultipart(text: string, contentType: string): Record<string, string | MultipartFile> {
  const boundary = /boundary=(.+)$/.exec(contentType)?.[1] ?? ''
  const fields: Record<string, string | MultipartFile> = {}
  for (const part of text.split(`--${boundary}`)) {
    const [head = '', ...rest] = part.split('\r\n\r\n')
    const name = /name="([^"]+)"/.exec(head)?.[1]
    if (!name) continue
    const value = rest.join('\r\n\r\n').replace(/\r\n$/, '')
    const filename = /filename="([^"]*)"/.exec(head)?.[1]
    fields[name] =
      filename === undefined
        ? value
        : {
            filename,
            contentType: /Content-Type: (.+)/i.exec(head)?.[1]?.trim() ?? '',
            size: value.length,
          }
  }
  return fields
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
      const contentType = input.headers.get('Content-Type') ?? ''
      const text = await input.text()
      const body = contentType.startsWith('multipart/form-data')
        ? parseMultipart(text, contentType)
        : text
          ? (JSON.parse(text) as unknown)
          : undefined
      const req: RecordedRequest = {
        method: input.method,
        path,
        query: url.searchParams,
        headers: input.headers,
        body,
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

export const POLICY = {
  version: '1.0',
  effective_date: '2026-12-07',
  controller: { name: 'Responsable de prueba', contact: 'privacidad@example.com' },
  processors: [
    { name: 'Google Cloud', purpose: 'Alojamiento', country: 'Estados Unidos' },
    { name: 'OpenAI', purpose: 'Notas de voz', country: 'Estados Unidos' },
  ],
  sections: [
    { id: 'responsable', title: 'Responsable del tratamiento', paragraphs: ['Quién responde.'] },
    { id: 'derechos', title: 'Tus derechos', paragraphs: ['Consultas en 10 días hábiles.'] },
  ],
}
