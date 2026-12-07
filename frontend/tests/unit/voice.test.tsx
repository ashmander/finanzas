import { act, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Schemas } from '../../src/api/client'
import { correctedFields } from '../../src/features/voice/corrections'
import {
  json,
  mockApi,
  problem,
  SESSION,
  type MultipartFile,
  type RecordedRequest,
} from './mockApi'
import { renderApp } from './renderApp'

type Account = Schemas['AccountOut']
type Category = Schemas['CategoryOut']
type VoiceDraftResult = Schemas['VoiceDraftResultOut']

const NU: Account = {
  id: '0193a000-0000-7000-8000-0000000000a1',
  name: 'Nu',
  type: 'savings',
  currency: 'COP',
  initial_balance: '0.00',
  balance: '500000.00',
  status: 'active',
  has_transactions: false,
  created_at: '2026-12-02T15:00:00Z',
}
const BANCOLOMBIA: Account = {
  ...NU,
  id: '0193a000-0000-7000-8000-0000000000a2',
  name: 'Bancolombia',
}
const WALLET_USD: Account = { ...NU, id: 'acc-usd', name: 'Wallet', currency: 'USD' }
const FOOD: Category = { id: 'cat-food', name: 'Alimentación', kind: 'expense', is_system: true }
const QUOTA = { limit: 20, used: 3, remaining: 17, resets_at: '2026-12-03T05:00:00Z' }
const NOTE_ID = `${'a'.repeat(32)}-${'b'.repeat(16)}.${'c'.repeat(32)}`
const OUTCOME_PATH = `/voice-drafts/${NOTE_ID}/outcome`

function result(draft: Partial<VoiceDraftResult['draft']> = {}): VoiceDraftResult {
  return {
    transcript: 'ayer pagué 50 mil en Rappi con la Nu',
    draft: {
      kind: 'expense',
      account_id: NU.id,
      from_account_id: null,
      to_account_id: null,
      amount: '50000.00',
      currency: 'COP',
      transaction_date: '2026-12-01',
      description: 'Rappi',
      category_id: FOOD.id,
      missing_fields: [],
      notices: [],
      confirmable: true,
      ...draft,
    },
    quota: { ...QUOTA, used: 4, remaining: 16 },
    note_id: NOTE_ID,
  }
}

// --- MediaRecorder / getUserMedia doubles ------------------------------------------------

const stopTrack = vi.fn()

class FakeMediaRecorder {
  static isTypeSupported = vi.fn((type: string) => type.startsWith('audio/webm'))
  static last: FakeMediaRecorder | null = null
  state: 'inactive' | 'recording' = 'inactive'
  ondataavailable: ((event: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  stream: MediaStream
  options: MediaRecorderOptions
  constructor(stream: MediaStream, options: MediaRecorderOptions) {
    this.stream = stream
    this.options = options
    FakeMediaRecorder.last = this
  }
  get mimeType() {
    return this.options.mimeType ?? ''
  }
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['fake-audio'], { type: this.mimeType }) })
    this.onstop?.()
  }
}

function installMicrophone(getUserMedia = vi.fn(() => Promise.resolve(fakeStream()))) {
  vi.stubGlobal('MediaRecorder', FakeMediaRecorder)
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia },
  })
  return getUserMedia
}

function fakeStream(): MediaStream {
  return { getTracks: () => [{ stop: stopTrack }] } as unknown as MediaStream
}

function voiceApi(
  onDraft: (req: RecordedRequest) => Response = () => json(result()),
  extra: Parameters<typeof mockApi>[0] = {},
) {
  return mockApi({
    'GET /me': () => json(SESSION),
    'GET /accounts': () => json([NU, BANCOLOMBIA]),
    'GET /categories': () => json([FOOD]),
    'GET /currencies': () =>
      json([
        { code: 'COP', exponent: 2 },
        { code: 'USD', exponent: 2 },
      ]),
    'GET /voice-drafts/quota': () => json(QUOTA),
    'POST /voice-drafts': onDraft,
    'POST /transactions': () => json({ id: 'tx-1' }, 201),
    [`POST ${OUTCOME_PATH}`]: () => new Response(null, { status: 204 }),
    ...extra,
  })
}

async function recordNote(user: ReturnType<typeof renderApp>['user'], ms = 2000) {
  await user.click(await screen.findByRole('button', { name: 'Grabar' }))
  await act(() => vi.advanceTimersByTimeAsync(ms)) // spec 003: < 1 s is never sent
  await user.click(await screen.findByRole('button', { name: 'Detener' }))
}

// --- Web Audio double (spec 003 R11: silence detection) ------------------------------------

class FakeAudioContext {
  static level = 0.2 // RMS the fake microphone produces
  static instances = 0
  /** iOS Safari: a context created outside a user gesture stays suspended. */
  static stuckSuspended = false
  closed = false
  state: 'running' | 'suspended' = FakeAudioContext.stuckSuspended ? 'suspended' : 'running'
  constructor() {
    FakeAudioContext.instances += 1
  }
  resume() {
    return Promise.resolve()
  }
  createMediaStreamSource() {
    return { connect: vi.fn() }
  }
  createAnalyser() {
    return {
      fftSize: 1024,
      getFloatTimeDomainData(buffer: Float32Array) {
        buffer.fill(FakeAudioContext.level)
      },
    }
  }
  close() {
    this.closed = true
    return Promise.resolve()
  }
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date('2026-12-02T15:00:00Z') })
  FakeMediaRecorder.last = null
  stopTrack.mockClear()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('registro por voz (US1)', () => {
  it('muestra las notas restantes del día', async () => {
    installMicrophone()
    voiceApi()
    renderApp('/voice')

    expect(await screen.findByText('Te quedan 17 notas de voz hoy')).toBeInTheDocument()
  })

  it('graba en webm/opus, envía multipart con la duración y muestra el borrador', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await user.click(await screen.findByRole('button', { name: 'Grabar' }))
    expect(FakeMediaRecorder.last?.options).toEqual({
      mimeType: 'audio/webm;codecs=opus',
      audioBitsPerSecond: 32000,
    })
    await act(() => vi.advanceTimersByTimeAsync(4000))
    await user.click(screen.getByRole('button', { name: 'Detener' }))

    expect(await screen.findByText(/ayer pagué 50 mil en Rappi con la Nu/)).toBeInTheDocument()
    const sent = calls.find((c) => c.path === '/voice-drafts')
    const form = sent?.body as Record<string, string | MultipartFile>
    expect(form.audio).toMatchObject({ contentType: 'audio/webm;codecs=opus' })
    expect(Number(form.duration_ms)).toBeGreaterThanOrEqual(4000)
    expect(Number(form.duration_ms)).toBeLessThan(5000)
    expect(sent?.headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(stopTrack).toHaveBeenCalled() // micrófono liberado

    expect(screen.getByLabelText('Cuenta')).toHaveValue(NU.id)
    expect(screen.getByLabelText('Monto')).toHaveValue('50000.00')
    expect(screen.getByLabelText('Fecha')).toHaveValue('2026-12-01')
    expect(screen.getByLabelText('Descripción')).toHaveValue('Rappi')
    expect(screen.getByLabelText('Categoría')).toHaveValue(FOOD.id)
    expect(screen.getByRole('radio', { name: 'Gasto' })).toBeChecked()
    expect(screen.getByText('Te quedan 16 notas de voz hoy')).toBeInTheDocument()
  })

  it('a los 15 s se detiene con cuenta regresiva y pregunta antes de enviar (spec 003)', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await user.click(await screen.findByRole('button', { name: 'Grabar' }))
    expect(screen.getByText('Quedan 15 s')).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(screen.getByText('Quedan 10 s')).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(10_000))

    expect(await screen.findByText('Llegaste al límite de 15 s')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/voice-drafts')).toBe(false)
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/voice-drafts')).toBe(true)
    })
    const form = calls.find((c) => c.path === '/voice-drafts')?.body as Record<string, string>
    expect(Number(form.duration_ms)).toBeLessThanOrEqual(15_000)
  })

  it('usa audio/mp4 cuando el navegador no soporta webm (Safari)', async () => {
    installMicrophone()
    FakeMediaRecorder.isTypeSupported.mockImplementation((t: string) => t === 'audio/mp4')
    voiceApi()
    const { user } = renderApp('/voice')

    await user.click(await screen.findByRole('button', { name: 'Grabar' }))

    expect(FakeMediaRecorder.last?.options.mimeType).toBe('audio/mp4')
    FakeMediaRecorder.isTypeSupported.mockImplementation((t: string) => t.startsWith('audio/webm'))
  })

  it('confirmar registra el gasto con los valores editados', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')
    await recordNote(user)

    const amount = await screen.findByLabelText('Monto')
    await user.clear(amount)
    await user.type(amount, '45000')
    await user.selectOptions(screen.getByLabelText('Cuenta'), BANCOLOMBIA.id)
    await user.click(screen.getByRole('button', { name: 'Confirmar' }))

    expect(await screen.findByText('Movimiento registrado')).toBeInTheDocument()
    const posted = calls.find((c) => c.method === 'POST' && c.path === '/transactions')
    expect(posted?.body).toEqual({
      account_id: BANCOLOMBIA.id,
      kind: 'expense',
      amount: '45000',
      transaction_date: '2026-12-01',
      description: 'Rappi',
      category_id: FOOD.id,
    })
  })

  it('descartar no registra nada', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')
    await recordNote(user)

    await user.click(await screen.findByRole('button', { name: 'Descartar' }))

    expect(screen.queryByLabelText('Monto')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Grabar' })).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/transactions')).toBe(false)
  })

  it('permiso de micrófono denegado: explica y ofrece el registro manual', async () => {
    installMicrophone(vi.fn(() => Promise.reject(new DOMException('denied', 'NotAllowedError'))))
    voiceApi()
    const { user } = renderApp('/voice')

    await user.click(await screen.findByRole('button', { name: 'Grabar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/permiso del micrófono/i)
    expect(screen.getByRole('link', { name: 'Registrar a mano' })).toHaveAttribute(
      'href',
      '/transactions/new',
    )
  })

  it('errores del servicio se explican sin registrar nada', async () => {
    installMicrophone()
    voiceApi(() =>
      problem(502, 'Voice service is unavailable', undefined, '/problems/voice_provider_error'),
    )
    const { user } = renderApp('/voice')
    await recordNote(user)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /servicio de voz no está disponible/i,
    )
    expect(screen.getByRole('link', { name: 'Registrar a mano' })).toBeInTheDocument()
  })

  it('el menú principal lleva a la grabación por voz', async () => {
    installMicrophone()
    voiceApi()
    const { user } = renderApp('/accounts')

    await user.click(await screen.findByRole('link', { name: 'Voz' }))

    expect(await screen.findByRole('heading', { name: 'Registrar por voz' })).toBeInTheDocument()
  })
})

describe('registro por voz: validación y casos límite', () => {
  async function draftWith(draft: Partial<VoiceDraftResult['draft']>, extra = {}) {
    installMicrophone()
    const calls = voiceApi(() => json(result(draft)), extra)
    const view = renderApp('/voice')
    await recordNote(view.user)
    return { ...view, calls }
  }

  it('cuenta y monto faltantes se resaltan y bloquean la confirmación hasta completarlos', async () => {
    const { user, calls } = await draftWith({
      account_id: null,
      amount: null,
      currency: null,
      missing_fields: ['account', 'amount'],
      confirmable: false,
    })

    const confirm = await screen.findByRole('button', { name: 'Confirmar' })
    expect(screen.getByLabelText('Cuenta')).toHaveAccessibleDescription('Elige una cuenta')
    expect(screen.getByLabelText('Cuenta')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Monto')).toHaveAccessibleDescription('Ingresa un monto')
    expect(screen.getByText(/Completa los campos marcados/)).toBeInTheDocument()
    expect(confirm).toBeDisabled()

    await user.selectOptions(screen.getByLabelText('Cuenta'), NU.id)
    expect(screen.getByLabelText('Cuenta')).not.toHaveAccessibleDescription('Elige una cuenta')
    expect(confirm).toBeDisabled()
    await user.type(screen.getByLabelText('Monto'), '30000')
    expect(confirm).toBeEnabled()
    expect(screen.queryByText(/Completa los campos marcados/)).not.toBeInTheDocument()

    await user.click(confirm)
    await screen.findByText('Movimiento registrado')
    const posted = calls.find((c) => c.path === '/transactions')?.body as Record<string, string>
    expect(posted).toMatchObject({ account_id: NU.id, amount: '30000' })
  })

  it('sin descripción ni categoría: lo pide al confirmar', async () => {
    const { user, calls } = await draftWith({ category_id: null, description: null })

    await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

    expect(screen.getByText('Escribe una descripción o elige una categoría')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/transactions')).toBe(false)
  })

  it('fecha futura: avisa y no deja confirmar', async () => {
    const { user, calls } = await draftWith({
      transaction_date: '2026-12-03',
      notices: ['future_date'],
      confirmable: false,
    })

    await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

    expect(screen.getByText('La fecha no puede ser futura')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/transactions')).toBe(false)
  })

  it('ingreso: cambia el tipo y limpia la categoría', async () => {
    const { user, calls } = await draftWith({ kind: 'income', category_id: null })

    expect(await screen.findByRole('radio', { name: 'Ingreso' })).toBeChecked()
    await user.click(screen.getByRole('radio', { name: 'Gasto' }))
    expect(screen.getByLabelText('Categoría')).toHaveValue('')
    await user.click(screen.getByRole('button', { name: 'Confirmar' }))

    await screen.findByText('Movimiento registrado')
    const posted = calls.find((c) => c.path === '/transactions')?.body as { kind: string }
    expect(posted.kind).toBe('expense')
  })

  it('error de validación del servidor al confirmar se muestra en el campo', async () => {
    const { user } = await draftWith(
      {},
      {
        'POST /transactions': () =>
          problem(
            422,
            'Account is archived',
            [{ field: 'account_id', message: 'x' }],
            '/problems/account_archived',
          ),
      },
    )

    await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

    expect(await screen.findByText('La cuenta está archivada')).toBeInTheDocument()
  })

  it('error inesperado al confirmar muestra una alerta', async () => {
    const { user } = await draftWith({}, { 'POST /transactions': () => problem(500, 'boom') })

    await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/No se pudo registrar/)
  })

  it('nota no soportada: explica y permite grabar otra', async () => {
    const { user } = await draftWith({
      kind: null,
      account_id: null,
      amount: null,
      currency: null,
      notices: ['unsupported_intent'],
      confirmable: false,
    })

    expect(await screen.findByRole('alert')).toHaveTextContent(/solo se registran gastos/)
    await user.click(screen.getByRole('button', { name: 'Grabar otra nota' }))
    expect(screen.getByRole('button', { name: 'Grabar' })).toBeInTheDocument()
  })

  it('varios movimientos en una nota: pide una nota por movimiento y permite regrabar', async () => {
    const { user, calls } = await draftWith({
      kind: null,
      account_id: null,
      amount: null,
      currency: null,
      category_id: null,
      description: null,
      notices: ['multiple_entries'],
      confirmable: false,
    })

    expect(await screen.findByRole('alert')).toHaveTextContent(/describe varios movimientos/)
    expect(screen.queryByRole('button', { name: 'Confirmar' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Grabar otra nota' }))
    expect(screen.getByRole('button', { name: 'Grabar' })).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/transactions')).toBe(false)
  })

  it('monto no entendido: queda vacío y marcado como faltante', async () => {
    await draftWith({
      amount: null,
      missing_fields: ['amount'],
      notices: ['invalid_amount'],
      confirmable: false,
    })

    expect(await screen.findByLabelText('Monto')).toHaveAccessibleDescription('Ingresa un monto')
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeDisabled()
  })

  it('nota de transferencia: origen y destino editables y confirma con la transferencia', async () => {
    const DAVIVIENDA: Account = { ...NU, id: 'acc-dav', name: 'Davivienda' }
    const { user, calls } = await draftWith(
      {
        kind: 'transfer',
        account_id: null,
        from_account_id: BANCOLOMBIA.id,
        to_account_id: NU.id,
        amount: '200000.00',
        category_id: null,
        description: null,
      },
      {
        'GET /accounts': () => json([NU, BANCOLOMBIA, DAVIVIENDA, WALLET_USD]),
        'POST /transfers': () => json({ id: 'tr-1' }, 201),
      },
    )

    expect(await screen.findByRole('radio', { name: 'Transferencia' })).toBeChecked()
    expect(screen.getByLabelText('Origen')).toHaveValue(BANCOLOMBIA.id)
    expect(screen.getByLabelText('Destino')).toHaveValue(NU.id)
    expect(screen.queryByLabelText('Cuenta')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Categoría')).not.toBeInTheDocument()
    // Destinations: other accounts in the source currency only.
    const destinations = within(screen.getByLabelText('Destino'))
      .getAllByRole('option')
      .map((o) => o.textContent)
    expect(destinations).toEqual(['Elige la cuenta destino', 'Nu (COP)', 'Davivienda (COP)'])

    await user.selectOptions(screen.getByLabelText('Destino'), DAVIVIENDA.id)
    await user.click(screen.getByRole('button', { name: 'Confirmar' }))

    expect(await screen.findByText('Transferencia registrada')).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/transfers')?.body).toEqual({
      from_account_id: BANCOLOMBIA.id,
      to_account_id: DAVIVIENDA.id,
      amount: '200000.00',
      transaction_date: '2026-12-01',
    })
    expect(calls.some((c) => c.path === '/transactions')).toBe(false)
  })

  it('transferencia entre monedas distintas: avisa y pide elegir las cuentas', async () => {
    const { user } = await draftWith(
      {
        kind: 'transfer',
        account_id: null,
        from_account_id: null,
        to_account_id: null,
        amount: '100',
        currency: null,
        category_id: null,
        description: null,
        missing_fields: ['from_account', 'to_account'],
        notices: ['currency_mismatch'],
        confirmable: false,
      },
      { 'GET /accounts': () => json([NU, BANCOLOMBIA, WALLET_USD]) },
    )

    expect(await screen.findByText(/monedas distintas/)).toBeInTheDocument()
    expect(screen.getByLabelText('Origen')).toHaveAccessibleDescription('Elige la cuenta de origen')
    expect(screen.getByLabelText('Destino')).toHaveAccessibleDescription(
      'Elige la cuenta de destino',
    )
    const confirm = screen.getByRole('button', { name: 'Confirmar' })
    expect(confirm).toBeDisabled()

    await user.selectOptions(screen.getByLabelText('Origen'), WALLET_USD.id)
    expect(screen.getByLabelText('Destino')).toHaveAccessibleDescription(
      /No tienes otra cuenta activa en USD/,
    )
    await user.selectOptions(screen.getByLabelText('Origen'), NU.id)
    await user.selectOptions(screen.getByLabelText('Destino'), BANCOLOMBIA.id)
    expect(confirm).toBeEnabled()
  })

  it('cambiar el origen limpia un destino que ya no es válido', async () => {
    const { user } = await draftWith(
      {
        kind: 'transfer',
        account_id: null,
        from_account_id: BANCOLOMBIA.id,
        to_account_id: NU.id,
        category_id: null,
      },
      { 'GET /accounts': () => json([NU, BANCOLOMBIA, WALLET_USD]) },
    )

    await user.selectOptions(await screen.findByLabelText('Origen'), NU.id)

    expect(screen.getByLabelText('Destino')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeDisabled()
  })

  it('error de la transferencia al confirmar se muestra en el campo', async () => {
    const { user } = await draftWith(
      {
        kind: 'transfer',
        account_id: null,
        from_account_id: BANCOLOMBIA.id,
        to_account_id: NU.id,
        category_id: null,
      },
      {
        'POST /transfers': () =>
          problem(
            422,
            'x',
            [{ field: 'to_account_id', message: 'x' }],
            '/problems/same_account_transfer',
          ),
      },
    )

    await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

    expect(await screen.findByText('Elige una cuenta distinta al origen')).toBeInTheDocument()
  })

  it('cambiar de gasto a transferencia conserva la cuenta como origen', async () => {
    const { user } = await draftWith({})

    await user.click(await screen.findByRole('radio', { name: 'Transferencia' }))

    expect(screen.getByLabelText('Origen')).toHaveValue(NU.id)
    expect(screen.getByLabelText('Destino')).toHaveValue('')
  })

  it('sin notas restantes el botón de grabar se deshabilita', async () => {
    installMicrophone()
    mockApi({
      'GET /me': () => json(SESSION),
      'GET /accounts': () => json([NU]),
      'GET /voice-drafts/quota': () => json({ ...QUOTA, used: 20, remaining: 0 }),
    })
    renderApp('/voice')

    await screen.findByText('Te quedan 0 notas de voz hoy')
    expect(screen.getByRole('button', { name: 'Grabar' })).toBeDisabled()
  })

  it('navegador sin soporte de grabación', async () => {
    vi.stubGlobal('MediaRecorder', undefined)
    voiceApi()
    const { user } = renderApp('/voice')

    await user.click(await screen.findByRole('button', { name: 'Grabar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/no permite grabar audio/)
  })

  it.each([
    ['/problems/daily_quota_exceeded', 429, /límite de notas de voz de hoy/],
    ['about:blank', 429, /varias notas seguidas/],
    ['/problems/audio_unintelligible', 422, /No entendimos la nota/],
    ['/problems/voice_disabled', 503, /no está habilitado/],
    ['about:blank', 500, /No se pudo procesar la nota/],
  ])('error %s (%i) tiene su mensaje', async (type, status, message) => {
    installMicrophone()
    voiceApi(() => problem(status, 'x', undefined, type))
    const { user } = renderApp('/voice')
    await recordNote(user)

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })
})

// --- spec 003 US2: draft outcome (FR-012) --------------------------------------------------

describe('correctedFields (spec 003 data-model.md › CorrectableField)', () => {
  const draft = result().draft
  const submitted = {
    kind: 'expense' as const,
    account_id: NU.id,
    to_account_id: '',
    amount: '50000',
    transaction_date: '2026-12-01',
    description: 'Rappi',
    category_id: FOOD.id,
  }

  it('is empty when nothing changed (amount compared as a number)', () => {
    expect(correctedFields(draft, submitted)).toEqual([])
  })

  it('detects every field', () => {
    expect(
      correctedFields(draft, {
        ...submitted,
        kind: 'income',
        account_id: BANCOLOMBIA.id,
        amount: '45000',
        transaction_date: '2026-11-30',
        description: 'Uber',
        category_id: '',
      }),
    ).toEqual(['kind', 'account', 'amount', 'date', 'description', 'category'])
  })

  it('maps the transfer source to account and the destination to to_account', () => {
    const transfer = result({
      kind: 'transfer',
      account_id: null,
      from_account_id: NU.id,
      to_account_id: BANCOLOMBIA.id,
      category_id: null,
    }).draft
    const asTransfer = { ...submitted, kind: 'transfer' as const, category_id: '' }
    expect(correctedFields(transfer, { ...asTransfer, to_account_id: BANCOLOMBIA.id })).toEqual([])
    expect(
      correctedFields(transfer, {
        ...asTransfer,
        account_id: BANCOLOMBIA.id,
        to_account_id: NU.id,
      }),
    ).toEqual(['account', 'to_account'])
  })

  it('changing an expense into a transfer marks kind, destination and category', () => {
    expect(
      correctedFields(draft, {
        ...submitted,
        kind: 'transfer',
        to_account_id: BANCOLOMBIA.id,
        category_id: '',
      }),
    ).toEqual(['kind', 'to_account', 'category'])
  })
})

describe('resultado del borrador (spec 003 US2)', () => {
  it('al confirmar informa los campos corregidos después de registrar', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')
    await recordNote(user)

    const amount = await screen.findByLabelText('Monto')
    await user.clear(amount)
    await user.type(amount, '45000')
    await user.click(screen.getByRole('button', { name: 'Confirmar' }))

    await waitFor(() => {
      expect(calls.some((c) => c.path === OUTCOME_PATH)).toBe(true)
    })
    const paths = calls.map((c) => c.path)
    expect(paths.indexOf(OUTCOME_PATH)).toBeGreaterThan(paths.indexOf('/transactions'))
    expect(calls.find((c) => c.path === OUTCOME_PATH)?.body).toEqual({
      outcome: 'confirmed',
      corrected_fields: ['amount'],
    })
  })

  it('al descartar informa descartado sin campos', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')
    await recordNote(user)

    await user.click(await screen.findByRole('button', { name: 'Descartar' }))

    await waitFor(() => {
      expect(calls.find((c) => c.path === OUTCOME_PATH)?.body).toEqual({
        outcome: 'discarded',
        corrected_fields: [],
      })
    })
  })

  it('si informar falla se reintenta una vez y no se muestra error', async () => {
    installMicrophone()
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    const calls = voiceApi(undefined, {
      [`POST ${OUTCOME_PATH}`]: () => problem(503, 'Unavailable'),
    })
    const { user } = renderApp('/voice')
    await recordNote(user)
    await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

    expect(await screen.findByText('Movimiento registrado')).toBeInTheDocument()
    await waitFor(() => {
      expect(calls.filter((c) => c.path === OUTCOME_PATH)).toHaveLength(2)
    })
    await waitFor(() => {
      expect(warn).toHaveBeenCalled()
    })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    warn.mockRestore()
  })
})

// --- spec 003 US5: no gastar notas en grabaciones inútiles ---------------------------------

describe('grabador sin envíos inútiles (spec 003 US5)', () => {
  beforeEach(() => {
    FakeAudioContext.level = 0.2
    FakeAudioContext.instances = 0
    FakeAudioContext.stuckSuspended = false
  })

  const sentNotes = (calls: RecordedRequest[]) =>
    calls.filter((c) => c.method === 'POST' && c.path === '/voice-drafts')

  it('Cancelar descarta la grabación sin enviarla y libera el micrófono', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await user.click(await screen.findByRole('button', { name: 'Grabar' }))
    await act(() => vi.advanceTimersByTimeAsync(3000))
    await user.click(screen.getByRole('button', { name: 'Cancelar' }))

    expect(await screen.findByRole('button', { name: 'Grabar' })).toBeInTheDocument()
    expect(sentNotes(calls)).toHaveLength(0)
    expect(stopTrack).toHaveBeenCalled()
  })

  it('menos de 1 s: no se envía y dice que no escuchó nada', async () => {
    installMicrophone()
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await recordNote(user, 500)

    expect(await screen.findByText('No escuché nada')).toBeInTheDocument()
    expect(sentNotes(calls)).toHaveLength(0)
    expect(stopTrack).toHaveBeenCalled()
  })

  it('silencio (nivel bajo el umbral): no se envía', async () => {
    installMicrophone()
    vi.stubGlobal('AudioContext', FakeAudioContext)
    FakeAudioContext.level = 0.001
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await recordNote(user, 3000)

    expect(await screen.findByText('No escuché nada')).toBeInTheDocument()
    expect(sentNotes(calls)).toHaveLength(0)
  })

  it('con voz por encima del umbral se envía normalmente', async () => {
    installMicrophone()
    vi.stubGlobal('AudioContext', FakeAudioContext)
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await recordNote(user, 3000)

    expect(await screen.findByLabelText('Monto')).toBeInTheDocument()
    expect(sentNotes(calls)).toHaveLength(1)
    expect(FakeAudioContext.instances).toBe(1)
  })

  it('al límite de 15 s, Descartar no envía nada', async () => {
    installMicrophone()
    vi.stubGlobal('AudioContext', FakeAudioContext)
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await user.click(await screen.findByRole('button', { name: 'Grabar' }))
    await act(() => vi.advanceTimersByTimeAsync(15_000))
    expect(await screen.findByText('Llegaste al límite de 15 s')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Descartar' }))

    expect(await screen.findByRole('button', { name: 'Grabar' })).toBeInTheDocument()
    expect(sentNotes(calls)).toHaveLength(0)
    expect(stopTrack).toHaveBeenCalled()
  })

  it('con el medidor suspendido (sin medición) se envía igual', async () => {
    installMicrophone()
    vi.stubGlobal('AudioContext', FakeAudioContext)
    FakeAudioContext.stuckSuspended = true
    FakeAudioContext.level = 0 // a suspended analyser reads zeros
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await recordNote(user, 3000)

    await waitFor(() => {
      expect(sentNotes(calls)).toHaveLength(1)
    })
  })

  it('sin Web Audio en el navegador se omite la medición y se envía', async () => {
    installMicrophone() // jsdom has no AudioContext
    const calls = voiceApi()
    const { user } = renderApp('/voice')

    await recordNote(user, 3000)

    await waitFor(() => {
      expect(sentNotes(calls)).toHaveLength(1)
    })
  })
})
