import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { ApiError } from '../../api/client'
import { Button } from '../../components/Button'
import { FormField } from '../../components/FormField'
import { Input } from '../../components/Input'
import { MoneyText } from '../../components/MoneyText'
import { ProblemAlert } from '../../components/ProblemAlert'
import { formatDate } from '../../lib/dates'
import { formatMoney } from '../../lib/money'
import { useDocumentTitle } from '../../lib/useDocumentTitle'
import { useAccount } from '../accounts/hooks'
import { ACCOUNT_TYPE_LABELS } from '../accounts/labels'
import { useBalanceAsOf, useLedger } from './hooks'
import { transactionLabel } from './messages'
import { TransactionBadges } from './TransactionBadges'
import { VoidButton } from './VoidButton'

const RANGE_ERROR = 'La fecha inicial no puede ser posterior a la final'

/** Account history with running balance, date filter and cursor pagination (FR-013, FR-014). */
export function AccountHistoryPage() {
  const { accountId = '' } = useParams()
  const accountQuery = useAccount(accountId)
  const notFound = accountQuery.error instanceof ApiError && accountQuery.error.status === 404
  useDocumentTitle(notFound ? 'Cuenta no encontrada' : accountQuery.data?.name)

  if (notFound) {
    return (
      <section className="flex flex-col gap-2">
        <p className="text-sm text-slate-600">Cuenta no encontrada.</p>
        <Link to="/" className="text-sm font-medium text-emerald-700 hover:underline">
          Volver al resumen
        </Link>
      </section>
    )
  }
  const account = accountQuery.data

  return (
    <section className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link to="/" className="text-sm text-emerald-700 hover:underline">
            ← Resumen
          </Link>
          <h1 className="text-2xl font-semibold text-slate-900">{account?.name ?? 'Cuenta'}</h1>
          {account && (
            <p className="text-sm text-slate-600">
              {ACCOUNT_TYPE_LABELS[account.type]} · {account.currency}
              {account.status === 'archived' && ' · Archivada'}
            </p>
          )}
        </div>
        {account && (
          <p className="text-right text-sm text-slate-600">
            Saldo actual
            <MoneyText
              amount={account.balance}
              currency={account.currency}
              className="block text-2xl font-semibold"
            />
          </p>
        )}
      </div>
      {accountQuery.isError && !(accountQuery.error instanceof ApiError) && (
        <ProblemAlert message="No se pudo cargar la cuenta." error={accountQuery.error} />
      )}
      <DateFilter />
      <BalanceAsOf accountId={accountId} />
      <Ledger accountId={accountId} />
    </section>
  )
}

function DateFilter() {
  const [params, setParams] = useSearchParams()
  const [from, setFrom] = useState(params.get('from') ?? '')
  const [to, setTo] = useState(params.get('to') ?? '')
  const [error, setError] = useState<string | null>(null)

  const apply = () => {
    if (from && to && from > to) {
      setError(RANGE_ERROR)
      return
    }
    setError(null)
    const next = new URLSearchParams()
    if (from) next.set('from', from)
    if (to) next.set('to', to)
    setParams(next)
  }

  const clear = () => {
    setFrom('')
    setTo('')
    setError(null)
    setParams(new URLSearchParams())
  }

  return (
    <form
      noValidate
      aria-label="Filtrar por fechas"
      onSubmit={(e) => {
        e.preventDefault()
        apply()
      }}
      className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-3"
    >
      <FormField id="history-from" label="Desde" error={error ?? undefined}>
        <Input
          id="history-from"
          type="date"
          value={from}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? 'history-from-error' : undefined}
          onChange={(e) => {
            setFrom(e.target.value)
          }}
        />
      </FormField>
      <FormField id="history-to" label="Hasta">
        <Input
          id="history-to"
          type="date"
          value={to}
          onChange={(e) => {
            setTo(e.target.value)
          }}
        />
      </FormField>
      <Button type="submit">Filtrar</Button>
      <Button variant="secondary" onClick={clear}>
        Limpiar
      </Button>
    </form>
  )
}

function BalanceAsOf({ accountId }: { accountId: string }) {
  const [day, setDay] = useState('')
  const [asOf, setAsOf] = useState<string | null>(null)
  const balance = useBalanceAsOf(accountId, asOf)

  return (
    <form
      noValidate
      aria-label="Saldo a una fecha"
      onSubmit={(e) => {
        e.preventDefault()
        if (day) setAsOf(day)
      }}
      className="flex flex-wrap items-end gap-3"
    >
      <FormField id="balance-as-of-day" label="Saldo al día">
        <Input
          id="balance-as-of-day"
          type="date"
          value={day}
          onChange={(e) => {
            setDay(e.target.value)
          }}
        />
      </FormField>
      <Button type="submit" variant="secondary">
        Consultar
      </Button>
      {balance.data && (
        <p data-testid="balance-as-of" className="text-sm text-slate-700">
          Saldo al {formatDate(balance.data.as_of)}:{' '}
          <MoneyText
            amount={balance.data.balance.amount}
            currency={balance.data.balance.currency}
            className="font-semibold"
          />
        </p>
      )}
      {balance.isError && (
        <ProblemAlert message="No se pudo consultar el saldo." error={balance.error} />
      )}
    </form>
  )
}

function Ledger({ accountId }: { accountId: string }) {
  const [params] = useSearchParams()
  const from = params.get('from') ?? undefined
  const to = params.get('to') ?? undefined
  const ledger = useLedger(accountId, { from, to })
  const sentinel = useRef<HTMLDivElement>(null)
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = ledger

  // Infinite scroll where supported; the "Cargar más" button always works.
  useEffect(() => {
    const node = sentinel.current
    if (!node || !hasNextPage || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting) && !isFetchingNextPage) void fetchNextPage()
    })
    observer.observe(node)
    return () => {
      observer.disconnect()
    }
  }, [hasNextPage, isFetchingNextPage, fetchNextPage])

  if (ledger.isPending) {
    return (
      <p role="status" className="text-sm text-slate-500">
        Cargando movimientos…
      </p>
    )
  }
  if (ledger.isError) {
    return ledger.error instanceof ApiError && ledger.error.status === 404 ? null : (
      <ProblemAlert message="No se pudieron cargar los movimientos." error={ledger.error} />
    )
  }

  const items = ledger.data.pages.flatMap((page) => page.items)
  const closing = ledger.data.pages[0]?.closing_balance
  const filtered = Boolean(from ?? to)

  return (
    <section aria-labelledby="ledger-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="ledger-title" className="text-lg font-semibold text-slate-900">
          Movimientos
        </h2>
        {closing && (
          <p data-testid="closing-balance" className="text-sm text-slate-600">
            {filtered ? 'Saldo al cierre del período' : 'Saldo al cierre'}:{' '}
            <MoneyText
              amount={closing.amount}
              currency={closing.currency}
              className="font-semibold"
            />
          </p>
        )}
      </div>
      {items.length === 0 ? (
        <p className="text-sm text-slate-600">
          {filtered
            ? 'No hay movimientos en este período.'
            : 'Esta cuenta aún no tiene movimientos.'}
        </p>
      ) : (
        <ul
          aria-labelledby="ledger-title"
          className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white"
        >
          {items.map((tx) => (
            <li
              key={tx.id}
              data-transaction-id={tx.id}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
            >
              <div className="flex flex-col">
                <span
                  className={`font-medium ${tx.is_voided ? 'text-slate-500 line-through' : ''}`}
                >
                  {transactionLabel(tx)}
                </span>
                <span className="flex flex-wrap gap-2 text-xs text-slate-500">
                  <span>{formatDate(tx.transaction_date)}</span>
                  {tx.category && tx.description && <span>{tx.category.name}</span>}
                  <TransactionBadges transaction={tx} />
                </span>
              </div>
              <div className="flex items-center gap-4">
                <div className="flex flex-col items-end">
                  <MoneyText
                    amount={tx.signed_amount}
                    currency={tx.currency}
                    className="font-medium"
                  />
                  <span className="text-xs text-slate-500">
                    {`Saldo ${formatMoney(tx.running_balance, tx.currency)}`}
                  </span>
                </div>
                <VoidButton transaction={tx} />
              </div>
            </li>
          ))}
        </ul>
      )}
      <div ref={sentinel} />
      {hasNextPage && (
        <Button
          variant="secondary"
          className="self-center"
          loading={isFetchingNextPage}
          onClick={() => void fetchNextPage()}
        >
          Cargar más
        </Button>
      )}
    </section>
  )
}
