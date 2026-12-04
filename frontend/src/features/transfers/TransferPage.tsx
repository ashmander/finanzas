import { zodResolver } from '@hookform/resolvers/zod'
import { useMemo, useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { ApiError } from '../../api/client'
import { Button } from '../../components/Button'
import { ConfirmAction } from '../../components/ConfirmAction'
import { fieldAria } from '../../components/fieldAria'
import { FormField } from '../../components/FormField'
import { Input, Select } from '../../components/Input'
import { MoneyText } from '../../components/MoneyText'
import { ProblemAlert } from '../../components/ProblemAlert'
import { todayIn } from '../../lib/dates'
import { parseAmountInput } from '../../lib/money'
import type { Account } from '../accounts/api'
import { useAccounts, useCurrencies } from '../accounts/hooks'
import { useSession } from '../auth/hooks'
import { FUTURE_DATE_MESSAGE, voidErrorMessage } from '../transactions/messages'
import type { Transfer } from './api'
import { useCreateTransfer, useVoidTransfer } from './hooks'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

const DESTINATION_REQUIRED = 'Elige la cuenta destino'

interface FormValues {
  from_account_id: string
  to_account_id: string
  amount: string
  transaction_date: string
  description: string
}
type Field = keyof FormValues

/** Spanish messages for transfer errors (problem `type` = /problems/{code}). */
const BY_CODE: Record<string, string> = {
  same_account_transfer: 'Elige una cuenta distinta al origen',
  currency_mismatch: 'Las cuentas deben tener la misma moneda',
  account_archived: 'La cuenta está archivada',
  future_date: FUTURE_DATE_MESSAGE,
  invalid_amount: 'Monto inválido',
  amount_out_of_range: 'El monto máximo es 999.999.999.999,99',
  not_found: 'No encontrada',
}
const FIELDS: readonly string[] = [
  'from_account_id',
  'to_account_id',
  'amount',
  'transaction_date',
  'description',
]

function serverFieldErrors(error: unknown): [Field, string][] {
  if (!(error instanceof ApiError)) return []
  const code = error.problem?.type.split('/').pop() ?? ''
  return Object.entries(error.fieldErrors())
    .filter(([field]) => FIELDS.includes(field))
    .map(([field, message]) => [field as Field, BY_CODE[code] ?? message])
}

export function TransferPage() {
  useDocumentTitle('Transferir')
  const accountsQuery = useAccounts('active')
  const { data: session } = useSession()
  const accounts = accountsQuery.data ?? []

  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-slate-900">Transferir</h1>
      {accountsQuery.isPending && (
        <p role="status" className="text-sm text-slate-500">
          Cargando cuentas…
        </p>
      )}
      {accountsQuery.isError && <ProblemAlert message="No se pudieron cargar las cuentas." />}
      {accountsQuery.isSuccess && accounts.length < 2 && (
        <p className="text-sm text-slate-600">
          Necesitas al menos dos cuentas activas para transferir.{' '}
          <Link to="/accounts" className="font-medium text-emerald-700 hover:underline">
            Ir a Cuentas
          </Link>
        </p>
      )}
      {accounts.length >= 2 && session && (
        <TransferForm accounts={accounts} timezone={session.user.timezone} />
      )}
    </section>
  )
}

function TransferForm({ accounts, timezone }: { accounts: Account[]; timezone: string }) {
  const today = todayIn(timezone)
  const { data: currencies = [] } = useCurrencies()
  const createMutation = useCreateTransfer()
  const [recent, setRecent] = useState<Transfer[]>([])
  const [status, setStatus] = useState<string | null>(null)
  const byId = useMemo(() => new Map(accounts.map((a) => [a.id, a])), [accounts])

  const exponentOf = useMemo(() => {
    const exponents = new Map(currencies.map((c) => [c.code, c.exponent]))
    return (accountId: string) => exponents.get(byId.get(accountId)?.currency ?? '') ?? 2
  }, [currencies, byId])

  const schema = useMemo(
    () =>
      z
        .object({
          from_account_id: z.string().min(1, { error: 'Elige la cuenta origen' }),
          to_account_id: z.string().min(1, { error: DESTINATION_REQUIRED }),
          amount: z.string(),
          transaction_date: z.iso
            .date({ error: 'Ingresa una fecha' })
            .refine((value) => value <= today, { error: FUTURE_DATE_MESSAGE }),
          description: z.string().trim().max(200, { error: 'Máximo 200 caracteres' }),
        })
        .superRefine((values, ctx) => {
          const parsed = parseAmountInput(values.amount, exponentOf(values.from_account_id))
          if (!parsed.ok) ctx.addIssue({ code: 'custom', path: ['amount'], message: parsed.error })
        }),
    [exponentOf, today],
  )

  const {
    register,
    control,
    handleSubmit,
    setError,
    setValue,
    resetField,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      from_account_id: accounts[0]?.id ?? '',
      to_account_id: '',
      amount: '',
      transaction_date: today,
      description: '',
    },
  })
  const [fromId, toId] = useWatch({ control, name: ['from_account_id', 'to_account_id'] })
  const source = byId.get(fromId)
  const destination = byId.get(toId)
  // FR-010: only other accounts in the same currency are valid destinations.
  const destinations = accounts.filter((a) => a.id !== fromId && a.currency === source?.currency)

  const onSubmit = handleSubmit((values) => {
    setStatus(null)
    const parsed = parseAmountInput(values.amount, exponentOf(values.from_account_id))
    if (!parsed.ok) return
    createMutation.mutate(
      {
        from_account_id: values.from_account_id,
        to_account_id: values.to_account_id,
        amount: parsed.value,
        transaction_date: values.transaction_date,
        ...(values.description ? { description: values.description } : {}),
      },
      {
        onSuccess: (transfer) => {
          setRecent((items) => [transfer, ...items])
          setStatus('Transferencia registrada')
          resetField('amount')
          resetField('description')
        },
        onError: (error) => {
          for (const [field, message] of serverFieldErrors(error)) setError(field, { message })
        },
      },
    )
  })

  const unexpectedError =
    createMutation.isError && serverFieldErrors(createMutation.error).length === 0

  return (
    <>
      <form
        noValidate
        onSubmit={(e) => void onSubmit(e)}
        className="grid gap-4 rounded-lg border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2"
      >
        <div className="sm:col-span-2">
          <ProblemAlert
            message={
              unexpectedError ? 'No se pudo registrar la transferencia. Inténtalo de nuevo.' : null
            }
          />
        </div>
        <FormField id="from_account_id" label="Origen" error={errors.from_account_id?.message}>
          <Select
            {...fieldAria('from_account_id', errors.from_account_id?.message)}
            {...register('from_account_id', {
              onChange: () => {
                setValue('to_account_id', '')
              },
            })}
          >
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.currency})
              </option>
            ))}
          </Select>
        </FormField>
        <FormField
          id="to_account_id"
          label="Destino"
          error={errors.to_account_id?.message}
          hint={
            source && destinations.length === 0
              ? `No tienes otra cuenta activa en ${source.currency}.`
              : undefined
          }
        >
          <Select
            {...fieldAria(
              'to_account_id',
              errors.to_account_id?.message,
              destinations.length === 0 ? 'hint' : undefined,
            )}
            {...register('to_account_id')}
          >
            <option value="">{DESTINATION_REQUIRED}</option>
            {destinations.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.currency})
              </option>
            ))}
          </Select>
        </FormField>
        <p className="text-sm text-slate-600">
          {source && (
            <>
              Saldo origen:{' '}
              <MoneyText
                amount={source.balance}
                currency={source.currency}
                className="font-medium"
              />
            </>
          )}
        </p>
        <p className="text-sm text-slate-600">
          {destination && (
            <>
              Saldo destino:{' '}
              <MoneyText
                amount={destination.balance}
                currency={destination.currency}
                className="font-medium"
              />
            </>
          )}
        </p>
        <FormField
          id="amount"
          label="Monto"
          error={errors.amount?.message}
          hint={source ? `En ${source.currency}. Usa coma o punto para decimales.` : undefined}
        >
          <Input
            inputMode="decimal"
            autoComplete="off"
            {...fieldAria('amount', errors.amount?.message, source ? 'hint' : undefined)}
            {...register('amount')}
          />
        </FormField>
        <FormField id="transaction_date" label="Fecha" error={errors.transaction_date?.message}>
          <Input
            type="date"
            max={today}
            {...fieldAria('transaction_date', errors.transaction_date?.message)}
            {...register('transaction_date')}
          />
        </FormField>
        <div className="sm:col-span-2">
          <FormField
            id="description"
            label="Descripción"
            error={errors.description?.message}
            hint="Opcional."
          >
            <Input
              autoComplete="off"
              {...fieldAria('description', errors.description?.message, 'hint')}
              {...register('description')}
            />
          </FormField>
        </div>
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button
            type="submit"
            loading={createMutation.isPending}
            disabled={destinations.length === 0}
          >
            Transferir
          </Button>
          {status && (
            <p role="status" className="text-sm text-emerald-700">
              {status}
            </p>
          )}
        </div>
      </form>
      <RecentTransfers
        items={recent}
        accounts={byId}
        onVoided={(voided) => {
          setRecent((items) => items.map((t) => (t.id === voided.id ? voided : t)))
          setStatus('Transferencia anulada')
        }}
      />
    </>
  )
}

function RecentTransfers({
  items,
  accounts,
  onVoided,
}: {
  items: Transfer[]
  accounts: Map<string, Account>
  onVoided: (transfer: Transfer) => void
}) {
  if (items.length === 0) return null
  const name = (id: string) => accounts.get(id)?.name ?? 'Cuenta'

  return (
    <section aria-labelledby="recent-transfers-title" className="flex flex-col gap-2">
      <h2 id="recent-transfers-title" className="text-lg font-semibold text-slate-900">
        Transferencias registradas ahora
      </h2>
      <ul
        aria-labelledby="recent-transfers-title"
        className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white"
      >
        {items.map((transfer) => (
          <li
            key={transfer.id}
            className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
          >
            <div className="flex flex-col">
              <span
                className={`font-medium ${transfer.is_voided ? 'text-slate-500 line-through' : ''}`}
              >
                {`${name(transfer.from_account_id)} → ${name(transfer.to_account_id)}`}
              </span>
              <span className="flex gap-2 text-xs text-slate-500">
                <span>{transfer.transaction_date}</span>
                {transfer.description && <span>{transfer.description}</span>}
                {transfer.is_voided && (
                  <span className="rounded bg-slate-200 px-1.5 text-slate-700">Anulada</span>
                )}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <MoneyText
                amount={transfer.amount}
                currency={transfer.currency}
                className="font-medium"
              />
              {!transfer.is_voided && <VoidTransfer transfer={transfer} onVoided={onVoided} />}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function VoidTransfer({
  transfer,
  onVoided,
}: {
  transfer: Transfer
  onVoided: (transfer: Transfer) => void
}) {
  const voidMutation = useVoidTransfer()
  return (
    <ConfirmAction
      label="Anular transferencia"
      question="¿Anular la transferencia completa?"
      pending={voidMutation.isPending}
      error={voidMutation.isError ? voidErrorMessage(voidMutation.error) : null}
      onOpen={() => {
        voidMutation.reset()
      }}
      onConfirm={(close) => {
        voidMutation.mutate(transfer.id, {
          onSuccess: (voided) => {
            close()
            onVoided(voided)
          },
          onError: close,
        })
      }}
    />
  )
}
