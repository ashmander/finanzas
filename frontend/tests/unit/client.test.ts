import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, NetworkError, api, shouldRetry, unwrap } from '../../src/api/client'
import { newReference } from '../../src/api/reference'
import { mockApi, problem } from './mockApi'

const SHORT_REF = /^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('shouldRetry', () => {
  it('never retries client errors such as 404', () => {
    expect(shouldRetry(0, new ApiError(404, null))).toBe(false)
    expect(shouldRetry(0, new ApiError(422, null))).toBe(false)
  })

  it('retries server and network errors a limited number of times', () => {
    expect(shouldRetry(0, new ApiError(503, null))).toBe(true)
    expect(shouldRetry(1, new TypeError('Failed to fetch'))).toBe(true)
    expect(shouldRetry(1, new NetworkError('7K3F-9QXA', new Date()))).toBe(true)
    expect(shouldRetry(2, new ApiError(500, null))).toBe(false)
  })
})

describe('newReference (spec 003 R1)', () => {
  it('is 8 Crockford base32 characters with a dash', () => {
    expect(newReference((bytes) => bytes.fill(0))).toBe('0000-0000')
    expect(newReference((bytes) => bytes.fill(255))).toBe('ZZZZ-ZZZZ')
    for (let i = 0; i < 100; i++) expect(newReference()).toMatch(SHORT_REF)
  })
})

describe('operation reference', () => {
  it('sends a fresh X-Request-ID with every request', async () => {
    const calls = mockApi({ 'GET /currencies': () => new Response('[]', { status: 200 }) })
    await unwrap(api.GET('/api/v1/currencies'))
    await unwrap(api.GET('/api/v1/currencies'))
    const [first, second] = calls.map((c) => c.headers.get('X-Request-ID'))
    expect(first).toMatch(SHORT_REF)
    expect(second).toMatch(SHORT_REF)
    expect(first).not.toBe(second)
  })

  it('exposes the server reference and the time on ApiError', async () => {
    vi.useFakeTimers({ now: new Date('2026-12-06T20:04:00Z'), toFake: ['Date'] })
    mockApi({
      'GET /currencies': () => {
        const response = problem(422, 'Account is archived')
        response.headers.set('X-Request-ID', '7K3F-9QXA')
        return response
      },
    })
    const error = await unwrap(api.GET('/api/v1/currencies')).catch((e: unknown) => e)
    vi.useRealTimers()
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).reference).toBe('7K3F-9QXA')
    expect((error as ApiError).occurredAt.toISOString()).toBe('2026-12-06T20:04:00.000Z')
  })

  it('turns a network failure into NetworkError with the reference it tried', async () => {
    const sent: string[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn((request: Request) => {
        sent.push(request.headers.get('X-Request-ID') ?? '')
        return Promise.reject(new TypeError('Failed to fetch'))
      }),
    )
    const error = await unwrap(api.GET('/api/v1/currencies')).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(NetworkError)
    expect((error as NetworkError).reference).toBe(sent[0])
    expect((error as NetworkError).reference).toMatch(SHORT_REF)
  })
})
