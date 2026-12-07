import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { api, unwrap, type Schemas } from '../../api/client'
import { MoneyText } from '../../components/MoneyText'
import { ProblemAlert } from '../../components/ProblemAlert'
import { ACCOUNT_TYPE_LABELS } from '../accounts/labels'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

type Summary = Schemas['SummaryOut']

const summaryQueryKey = ['summary'] as const

function fetchSummary(): Promise<Summary> {
  return unwrap(api.GET('/api/v1/summary'))
}

/** Home: active accounts with their balance and totals per currency (FR-012). */
export function SummaryPage() {
  useDocumentTitle('Resumen')
  const { data, isPending, isError, error } = useQuery({
    queryKey: summaryQueryKey,
    queryFn: fetchSummary,
  })

  return (
    <section className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-slate-900">Resumen</h1>
        <Link
          to="/transactions/new"
          className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
        >
          Registrar movimiento
        </Link>
      </div>
      {isPending && (
        <p role="status" className="text-sm text-slate-500">
          Cargando resumen…
        </p>
      )}
      {isError && <ProblemAlert message="No se pudo cargar el resumen." error={error} />}
      {data?.accounts.length === 0 && (
        <p className="text-sm text-slate-600">
          Aún no tienes cuentas activas.{' '}
          <Link to="/accounts" className="font-medium text-emerald-700 hover:underline">
            Crea tu primera cuenta
          </Link>
        </p>
      )}
      {data && data.accounts.length > 0 && (
        <>
          <section aria-labelledby="totals-title" className="flex flex-col gap-2">
            <h2 id="totals-title" className="text-sm font-medium text-slate-600">
              Totales por moneda
            </h2>
            <ul aria-labelledby="totals-title" className="flex flex-wrap gap-3">
              {data.totals_by_currency.map((total) => (
                <li
                  key={total.currency}
                  className="rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-xs"
                >
                  <span className="block text-xs text-slate-500">{total.currency}</span>
                  <MoneyText
                    amount={total.amount}
                    currency={total.currency}
                    className="text-xl font-semibold"
                  />
                </li>
              ))}
            </ul>
          </section>
          <section aria-labelledby="accounts-title" className="flex flex-col gap-2">
            <h2 id="accounts-title" className="text-sm font-medium text-slate-600">
              Cuentas activas
            </h2>
            <ul aria-labelledby="accounts-title" className="grid gap-3 sm:grid-cols-2">
              {data.accounts.map((account) => (
                <li
                  key={account.id}
                  aria-labelledby={`summary-${account.id}`}
                  className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-xs"
                >
                  <div className="flex flex-col">
                    <Link
                      id={`summary-${account.id}`}
                      to={`/accounts/${account.id}`}
                      className="font-medium text-slate-900 hover:text-emerald-700 hover:underline"
                    >
                      {account.name}
                    </Link>
                    <span className="text-xs text-slate-500">
                      {`${ACCOUNT_TYPE_LABELS[account.type]} · ${account.currency}`}
                    </span>
                  </div>
                  <MoneyText
                    amount={account.balance}
                    currency={account.currency}
                    className="font-semibold"
                  />
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </section>
  )
}
