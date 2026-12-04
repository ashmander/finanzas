import { describe, expect, it } from 'vitest'

import { ApiError, shouldRetry } from '../../src/api/client'

describe('shouldRetry', () => {
  it('never retries client errors such as 404', () => {
    expect(shouldRetry(0, new ApiError(404, null))).toBe(false)
    expect(shouldRetry(0, new ApiError(422, null))).toBe(false)
  })

  it('retries server and network errors a limited number of times', () => {
    expect(shouldRetry(0, new ApiError(503, null))).toBe(true)
    expect(shouldRetry(1, new TypeError('Failed to fetch'))).toBe(true)
    expect(shouldRetry(2, new ApiError(500, null))).toBe(false)
  })
})
