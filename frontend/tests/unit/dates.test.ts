import { describe, expect, it } from 'vitest'

import { todayIn } from '../../src/lib/dates'

describe('todayIn', () => {
  it('uses the calendar day of the given timezone', () => {
    const now = new Date('2026-12-03T03:00:00Z')
    expect(todayIn('America/Bogota', now)).toBe('2026-12-02')
    expect(todayIn('Asia/Tokyo', now)).toBe('2026-12-03')
  })
})

describe('formatDate', () => {
  it('formats a calendar date without shifting it across timezones', async () => {
    const { formatDate } = await import('../../src/lib/dates')
    expect(formatDate('2026-11-01')).toMatch(/^0?1 .*nov.* 2026$/)
  })
})
