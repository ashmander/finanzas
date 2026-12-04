import { describe, expect, it } from 'vitest'

import { todayIn } from '../../src/lib/dates'

describe('todayIn', () => {
  it('uses the calendar day of the given timezone', () => {
    const now = new Date('2026-12-03T03:00:00Z')
    expect(todayIn('America/Bogota', now)).toBe('2026-12-02')
    expect(todayIn('Asia/Tokyo', now)).toBe('2026-12-03')
  })
})
