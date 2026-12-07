import { useState } from 'react'
import { Link } from 'react-router'

import { ApiError } from '../../api/client'
import { Button } from '../../components/Button'
import { MoneyText } from '../../components/MoneyText'
import { ProblemAlert } from '../../components/ProblemAlert'
import type { Account } from './api'
import { AccountForm } from './AccountForm'
import { useAccounts, useArchiveAccount, useUnarchiveAccount } from './hooks'
import { ACCOUNT_TYPE_LABELS, DUPLICATE_NAME_MESSAGE } from './labels'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

type View = 'active' | 'archived'

const EMPTY_MESSAGE: Record<View, string> = {
  active: 'Aún no tienes cuentas activas.',
  archived: 'No tienes cuentas archivadas.',
}

function actionErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) return DUPLICATE_NAME_MESSAGE
  return 'No se pudo actualizar la cuenta. Inténtalo de nuevo.'
}

export function AccountsPage() {
  useDocumentTitle('Cuentas')
  const [view, setView] = useState<View>('active')
  const [editing, setEditing] = useState<Account | 'new' | null>(null)
  const accountsQuery = useAccounts(view)
  const archiveMutation = useArchiveAccount()
  const unarchiveMutation = useUnarchiveAccount()
  const actionError = archiveMutation.error ?? unarchiveMutation.error

  const changeView = (next: View) => {
    archiveMutation.reset()
    unarchiveMutation.reset()
    setEditing(null)
    setView(next)
  }

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-slate-900">Cuentas</h1>
        {editing === null && view === 'active' && (
          <Button
            onClick={() => {
              setEditing('new')
            }}
          >
            Nueva cuenta
          </Button>
        )}
      </div>

      <div role="group" aria-label="Estado de las cuentas" className="flex gap-2">
        {(['active', 'archived'] as const).map((option) => (
          <Button
            key={option}
            variant={view === option ? 'primary' : 'secondary'}
            aria-pressed={view === option}
            onClick={() => {
              changeView(option)
            }}
          >
            {option === 'active' ? 'Activas' : 'Archivadas'}
          </Button>
        ))}
      </div>

      {editing !== null && (
        <AccountForm
          key={editing === 'new' ? 'new' : editing.id}
          account={editing === 'new' ? undefined : editing}
          onDone={() => {
            setEditing(null)
          }}
        />
      )}

      <ProblemAlert
        message={actionError ? actionErrorMessage(actionError) : null}
        error={actionError}
      />
      {accountsQuery.isPending && (
        <p role="status" className="text-sm text-slate-500">
          Cargando cuentas…
        </p>
      )}
      {accountsQuery.isError && (
        <ProblemAlert message="No se pudieron cargar las cuentas." error={accountsQuery.error} />
      )}
      {accountsQuery.data?.length === 0 && (
        <p className="text-sm text-slate-600">{EMPTY_MESSAGE[view]}</p>
      )}
      {accountsQuery.data && accountsQuery.data.length > 0 && (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
          {accountsQuery.data.map((account) => (
            <li
              key={account.id}
              aria-labelledby={`account-${account.id}-name`}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
            >
              <div className="flex flex-col">
                <Link
                  id={`account-${account.id}-name`}
                  to={`/accounts/${account.id}`}
                  className="font-medium text-slate-900 hover:text-emerald-700 hover:underline"
                >
                  {account.name}
                </Link>
                <span className="text-xs text-slate-500">
                  <span>{ACCOUNT_TYPE_LABELS[account.type]}</span> · <span>{account.currency}</span>
                </span>
              </div>
              <div className="flex items-center gap-3">
                <MoneyText
                  amount={account.balance}
                  currency={account.currency}
                  className="font-medium"
                />
                {account.status === 'active' ? (
                  <>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setEditing(account)
                      }}
                    >
                      Editar
                    </Button>
                    <Button
                      variant="secondary"
                      loading={
                        archiveMutation.isPending && archiveMutation.variables === account.id
                      }
                      onClick={() => {
                        unarchiveMutation.reset()
                        archiveMutation.mutate(account.id)
                      }}
                    >
                      Archivar
                    </Button>
                  </>
                ) : (
                  <Button
                    variant="secondary"
                    loading={
                      unarchiveMutation.isPending && unarchiveMutation.variables === account.id
                    }
                    onClick={() => {
                      archiveMutation.reset()
                      unarchiveMutation.mutate(account.id)
                    }}
                  >
                    Reactivar
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
