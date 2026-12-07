/**
 * Typed API client generated from the backend OpenAPI document (`pnpm gen:api`).
 * Adds the CSRF header to state-changing requests and normalizes errors (RFC 9457).
 */
import createClient, { type Middleware } from 'openapi-fetch'

import { newReference } from './reference'
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type Problem = Schemas['Problem']

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS'])
const REQUEST_ID_HEADER = 'X-Request-ID'

let csrfToken: string | null = null

export function setCsrfToken(token: string | null): void {
  csrfToken = token
}

const unauthorizedListeners = new Set<() => void>()

/** Subscribe to "session expired" events (a 401 outside the auth endpoints). */
export function onUnauthorized(listener: () => void): () => void {
  unauthorizedListeners.add(listener)
  return () => {
    unauthorizedListeners.delete(listener)
  }
}

/** An error the user can report: its operation reference and when it happened (spec 003). */
export interface Reportable {
  readonly reference: string | null
  readonly occurredAt: Date
}

export class ApiError extends Error implements Reportable {
  readonly status: number
  readonly problem: Problem | null
  readonly reference: string | null
  readonly occurredAt: Date

  constructor(
    status: number,
    problem: Problem | null,
    reference: string | null = null,
    occurredAt: Date = new Date(),
  ) {
    super(problem?.title ?? `HTTP ${String(status)}`)
    this.name = 'ApiError'
    this.status = status
    this.problem = problem
    this.reference = reference ?? problem?.reference ?? null
    this.occurredAt = occurredAt
  }

  /** Field-level validation messages keyed by field name. */
  fieldErrors(): Record<string, string> {
    return Object.fromEntries((this.problem?.errors ?? []).map((e) => [e.field, e.message]))
  }
}

/** The request never got a response: offline, server down or timed out (spec 003 FR-006). */
export class NetworkError extends Error implements Reportable {
  readonly reference: string
  readonly occurredAt: Date

  constructor(reference: string, occurredAt: Date = new Date()) {
    super('Network error')
    this.name = 'NetworkError'
    this.reference = reference
    this.occurredAt = occurredAt
  }
}

export function isReportable(error: unknown): error is Reportable {
  return error instanceof ApiError || error instanceof NetworkError
}

function isProblem(value: unknown): value is Problem {
  return typeof value === 'object' && value !== null && 'status' in value && 'title' in value
}

const sessionMiddleware: Middleware = {
  onRequest({ request }) {
    if (!request.headers.has(REQUEST_ID_HEADER)) {
      request.headers.set(REQUEST_ID_HEADER, newReference())
    }
    if (!SAFE_METHODS.has(request.method) && csrfToken) {
      request.headers.set('X-CSRF-Token', csrfToken)
    }
    return request
  },
  onResponse({ request, response }) {
    const path = new URL(request.url).pathname
    if (response.status === 401 && !path.startsWith('/api/v1/auth/')) {
      unauthorizedListeners.forEach((listener) => {
        listener()
      })
    }
    return response
  },
  onError({ request }) {
    return new NetworkError(request.headers.get(REQUEST_ID_HEADER) ?? newReference())
  },
}

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  credentials: 'include',
  // Resolve fetch at call time so tests can stub it.
  fetch: (request) => globalThis.fetch(request),
})
api.use(sessionMiddleware)

interface FetchResult<T> {
  data?: T
  error?: unknown
  response: Response
}

/** Await an openapi-fetch call and return its data, or throw an ApiError. */
export async function unwrap<T>(call: Promise<FetchResult<T>>): Promise<T> {
  const { data, error, response } = await call
  if (!response.ok) {
    throw new ApiError(
      response.status,
      isProblem(error) ? error : null,
      response.headers.get(REQUEST_ID_HEADER),
    )
  }
  return data as T
}

const MAX_RETRIES = 2

/** Retry only what may succeed later: network and 5xx errors, never 4xx (404 stays 404). */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status < 500) return false
  return failureCount < MAX_RETRIES
}
