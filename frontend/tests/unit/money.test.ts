import { describe, expect, it } from 'vitest'

import { formatMoney, isNegativeAmount, parseAmountInput } from '../../src/lib/money'

// Intl uses narrow no-break spaces in some locales; normalize for readable assertions.
const plain = (s: string) => s.replace(/\s/g, ' ')

describe('formatMoney', () => {
  it('formats COP with es-CO grouping and decimals', () => {
    expect(plain(formatMoney('25500.00', 'COP'))).toBe('$ 25.500,00')
  })

  it('formats negative amounts', () => {
    expect(plain(formatMoney('-1200000.50', 'COP'))).toBe('-$ 1.200.000,50')
  })

  it('formats USD', () => {
    expect(plain(formatMoney('100.00', 'USD'))).toBe('US$ 100,00')
  })

  it('keeps precision for amounts beyond float range', () => {
    expect(plain(formatMoney('999999999999.99', 'COP'))).toBe('$ 999.999.999.999,99')
  })
})

describe('isNegativeAmount', () => {
  it.each([
    ['-0.01', true],
    ['0.00', false],
    ['-0.00', false],
    ['15.00', false],
  ])('%s → %s', (amount, expected) => {
    expect(isNegativeAmount(amount)).toBe(expected)
  })
})

describe('parseAmountInput', () => {
  it.each([
    ['25500', '25500'],
    ['25500,50', '25500.50'],
    ['25500.5', '25500.5'],
    ['  1200 ', '1200'],
    ['0,01', '0.01'],
  ])('accepts %j as %j', (input, expected) => {
    expect(parseAmountInput(input, 2)).toEqual({ ok: true, value: expected })
  })

  it.each([
    ['', 'Ingresa un monto'],
    ['abc', 'Monto inválido'],
    ['1.200.000', 'Monto inválido'],
    ['-5', 'Monto inválido'],
    ['0', 'El monto debe ser mayor que cero'],
    ['0,00', 'El monto debe ser mayor que cero'],
    ['10.001', 'Máximo 2 decimales'],
    ['1000000000000', 'El monto máximo es 999.999.999.999,99'],
  ])('rejects %j', (input, error) => {
    expect(parseAmountInput(input, 2)).toEqual({ ok: false, error })
  })

  it('respects currencies without decimals', () => {
    expect(parseAmountInput('1.5', 0)).toEqual({
      ok: false,
      error: 'Esta moneda no admite decimales',
    })
    expect(parseAmountInput('150', 0)).toEqual({ ok: true, value: '150' })
  })

  it('allows zero and negatives when requested (initial balance)', () => {
    expect(parseAmountInput('0', 2, { allowZero: true, allowNegative: true })).toEqual({
      ok: true,
      value: '0',
    })
    expect(parseAmountInput('-150,25', 2, { allowZero: true, allowNegative: true })).toEqual({
      ok: true,
      value: '-150.25',
    })
  })
})
