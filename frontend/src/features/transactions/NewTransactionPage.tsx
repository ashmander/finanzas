import { zodResolver } from '@hookform/resolvers/zod'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'

import { Button } from '../../components/Button'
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
import type { Transaction } from './api'
import { NewCategoryInline } from './NewCategoryInline'
import { RecentTransactions } from './RecentTransactions'
import { useCategories, useRecordTransaction } from './hooks'
import {
  DESCRIPTION_REQUIRED_MESSAGE,
  FUTURE_DATE_MESSAGE,
  transactionFieldErrors,
} from './messages'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

const KINDS = [
  { value: 'expense', label: 'Gasto' },
  { value: 'income', label: 'Ingreso' },
] as const

interface FormValues {
  account_id: string
  kind: 'income' | 'expense'
  amount: string
  transaction_date: string
  category_id: string
  description: string
}

function buildSchema(exponentOf: (accountId: string) => number, today: string) {
  return z
    .object({
      account_id: z.string().min(1, { error: 'Elige una cuenta' }),
      kind: z.enum(['income', 'expense']),
      amount: z.string(),
      transaction_date: z.iso
        .date({ error: 'Ingresa una fecha' })
        .refine((value) => value <= today, { error: FUTURE_DATE_MESSAGE }),
      category_id: z.string(),
      description: z.string().trim().max(200, { error: 'Máximo 200 caracteres' }),
    })
    .superRefine((values, ctx) => {
      const parsed = parseAmountInput(values.amount, exponentOf(values.account_id))
      if (!parsed.ok) ctx.addIssue({ code: 'custom', path: ['amount'], message: parsed.error })
      if (!values.category_id && !values.description) {
        ctx.addIssue({
          code: 'custom',
          path: ['description'],
          message: DESCRIPTION_REQUIRED_MESSAGE,
        })
      }
    })
}

export function NewTransactionPage() {
  useDocumentTitle('Registrar movimiento')
  const accountsQuery = useAccounts('active')
  const { data: session } = useSession()

  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-slate-900">Registrar movimiento</h1>
      {accountsQuery.isPending && (
        <p role="status" className="text-sm text-slate-500">
          Cargando cuentas…
        </p>
      )}
      {accountsQuery.isError && (
        <ProblemAlert message="No se pudieron cargar las cuentas." error={accountsQuery.error} />
      )}
      {accountsQuery.data?.length === 0 && (
        <p className="text-sm text-slate-600">
          Primero crea una cuenta para registrar movimientos.{' '}
          <Link to="/accounts" className="font-medium text-emerald-700 hover:underline">
            Ir a Cuentas
          </Link>
        </p>
      )}
      {accountsQuery.data && accountsQuery.data.length > 0 && session && (
        <TransactionForm accounts={accountsQuery.data} timezone={session.user.timezone} />
      )}
    </section>
  )
}

function TransactionForm({ accounts, timezone }: { accounts: Account[]; timezone: string }) {
  const today = todayIn(timezone)
  const { data: currencies = [] } = useCurrencies()
  const { data: categories = [] } = useCategories()
  const recordMutation = useRecordTransaction()
  const [recent, setRecent] = useState<Transaction[]>([])
  const [status, setStatus] = useState<string | null>(null)

  const exponentOf = useMemo(() => {
    const exponents = new Map(currencies.map((c) => [c.code, c.exponent]))
    return (accountId: string) => {
      const currency = accounts.find((a) => a.id === accountId)?.currency ?? ''
      return exponents.get(currency) ?? 2
    }
  }, [accounts, currencies])
  const schema = useMemo(() => buildSchema(exponentOf, today), [exponentOf, today])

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
      account_id: accounts[0]?.id ?? '',
      kind: 'expense',
      amount: '',
      transaction_date: today,
      category_id: '',
      description: '',
    },
  })
  const [kind, accountId] = useWatch({ control, name: ['kind', 'account_id'] })
  const account = accounts.find((a) => a.id === accountId)
  const kindCategories = categories.filter((c) => c.kind === kind)

  const onSubmit = handleSubmit((values) => {
    setStatus(null)
    const parsed = parseAmountInput(values.amount, exponentOf(values.account_id))
    if (!parsed.ok) return
    recordMutation.mutate(
      {
        account_id: values.account_id,
        kind: values.kind,
        amount: parsed.value,
        transaction_date: values.transaction_date,
        ...(values.description ? { description: values.description } : {}),
        ...(values.category_id ? { category_id: values.category_id } : {}),
      },
      {
        onSuccess: (tx) => {
          setRecent((items) => [tx, ...items])
          setStatus('Movimiento registrado')
          resetField('amount')
          resetField('description')
        },
        onError: (error) => {
          for (const [field, message] of Object.entries(transactionFieldErrors(error))) {
            setError(field as keyof FormValues, { message })
          }
        },
      },
    )
  })

  const onVoided = (original: Transaction, reversal: Transaction) => {
    setRecent((items) => [
      reversal,
      ...items.map((tx) =>
        tx.id === original.id ? { ...tx, is_voided: true, voided_by_id: reversal.id } : tx,
      ),
    ])
    setStatus('Movimiento anulado')
  }

  const unexpectedError =
    recordMutation.isError && Object.keys(transactionFieldErrors(recordMutation.error)).length === 0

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
              unexpectedError ? 'No se pudo registrar el movimiento. Inténtalo de nuevo.' : null
            }
            error={recordMutation.error}
          />
        </div>
        <fieldset className="flex gap-4 sm:col-span-2">
          <legend className="mb-1 text-sm font-medium text-slate-800">Tipo</legend>
          {KINDS.map((option) => (
            <label key={option.value} className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                value={option.value}
                {...register('kind', {
                  onChange: () => {
                    setValue('category_id', '')
                  },
                })}
              />
              {option.label}
            </label>
          ))}
        </fieldset>
        <FormField id="account_id" label="Cuenta" error={errors.account_id?.message}>
          <Select
            {...fieldAria('account_id', errors.account_id?.message)}
            {...register('account_id')}
          >
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.currency})
              </option>
            ))}
          </Select>
        </FormField>
        <div
          className="flex flex-col justify-end text-sm text-slate-600"
          data-testid="account-balance"
        >
          {account && (
            <span>
              Saldo actual:{' '}
              <MoneyText
                amount={account.balance}
                currency={account.currency}
                className="font-medium"
              />
            </span>
          )}
        </div>
        <FormField
          id="amount"
          label="Monto"
          error={errors.amount?.message}
          hint={account ? `En ${account.currency}. Usa coma o punto para decimales.` : undefined}
        >
          <Input
            inputMode="decimal"
            autoComplete="off"
            {...fieldAria('amount', errors.amount?.message, account ? 'hint' : undefined)}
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
        <div className="flex flex-col gap-2">
          <FormField id="category_id" label="Categoría" error={errors.category_id?.message}>
            <Controller
              control={control}
              name="category_id"
              render={({ field }) => (
                <Select {...fieldAria('category_id', errors.category_id?.message)} {...field}>
                  <option value="">Sin categoría</option>
                  {kindCategories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              )}
            />
          </FormField>
          <NewCategoryInline
            kind={kind}
            onCreated={(category) => {
              setValue('category_id', category.id, { shouldValidate: true })
            }}
          />
        </div>
        <FormField
          id="description"
          label="Descripción"
          error={errors.description?.message}
          hint="Opcional si eliges una categoría."
        >
          <Input
            autoComplete="off"
            {...fieldAria('description', errors.description?.message, 'hint')}
            {...register('description')}
          />
        </FormField>
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button type="submit" loading={recordMutation.isPending}>
            Guardar
          </Button>
          {status && (
            <p role="status" className="text-sm text-emerald-700">
              {status}
            </p>
          )}
        </div>
      </form>
      <RecentTransactions items={recent} onVoided={onVoided} />
    </>
  )
}
