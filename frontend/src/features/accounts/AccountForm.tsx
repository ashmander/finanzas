import { zodResolver } from '@hookform/resolvers/zod'
import { useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { ApiError } from '../../api/client'
import { Button } from '../../components/Button'
import { fieldAria } from '../../components/fieldAria'
import { FormField } from '../../components/FormField'
import { Input, Select } from '../../components/Input'
import { ProblemAlert } from '../../components/ProblemAlert'
import { parseAmountInput } from '../../lib/money'
import type { Account, AccountCreate, AccountType, AccountUpdate } from './api'
import { useCreateAccount, useCurrencies, useUpdateAccount } from './hooks'
import {
  ACCOUNT_TYPE_LABELS,
  ACCOUNT_TYPES,
  CURRENCY_LOCKED_MESSAGE,
  DUPLICATE_NAME_MESSAGE,
} from './labels'

const DEFAULT_CURRENCY = 'COP'
const FIELDS = ['name', 'type', 'currency', 'initial_balance'] as const
type FieldName = (typeof FIELDS)[number]

interface FormValues {
  name: string
  type: AccountType
  currency: string
  initial_balance: string
}

function buildSchema(exponents: ReadonlyMap<string, number>, isNew: boolean) {
  return z
    .object({
      name: z
        .string()
        .trim()
        .min(1, { error: 'Ingresa un nombre' })
        .max(60, { error: 'Máximo 60 caracteres' }),
      type: z.enum(ACCOUNT_TYPES as [AccountType, ...AccountType[]]),
      currency: z.string().length(3, { error: 'Selecciona una moneda' }),
      initial_balance: z.string(),
    })
    .superRefine((values, ctx) => {
      if (!isNew) return
      const exponent = exponents.get(values.currency) ?? 2
      const parsed = parseAmountInput(values.initial_balance, exponent, {
        allowZero: true,
        allowNegative: true,
      })
      if (!parsed.ok)
        ctx.addIssue({ code: 'custom', path: ['initial_balance'], message: parsed.error })
    })
}

function isField(field: string): field is FieldName {
  return (FIELDS as readonly string[]).includes(field)
}

interface AccountFormProps {
  /** Account to edit; omitted to create a new one. */
  account?: Account | undefined
  onDone: () => void
}

export function AccountForm({ account, onDone }: AccountFormProps) {
  const isNew = !account
  const { data: currencies = [] } = useCurrencies()
  const exponents = useMemo(
    () => new Map(currencies.map((c) => [c.code, c.exponent])),
    [currencies],
  )
  const schema = useMemo(() => buildSchema(exponents, isNew), [exponents, isNew])
  const createMutation = useCreateAccount()
  const updateMutation = useUpdateAccount()
  const mutation = isNew ? createMutation : updateMutation

  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: account?.name ?? '',
      type: account?.type ?? 'savings',
      currency: account?.currency ?? DEFAULT_CURRENCY,
      initial_balance: '0',
    },
  })

  const currencyLocked = account?.has_transactions ?? false
  const currencyCodes = currencies.length
    ? currencies.map((c) => c.code)
    : [account?.currency ?? DEFAULT_CURRENCY]

  const handleError = (error: unknown) => {
    if (!(error instanceof ApiError)) return
    if (error.status === 409) {
      setError('name', { message: DUPLICATE_NAME_MESSAGE }, { shouldFocus: true })
      return
    }
    if (error.problem?.type.endsWith('currency_locked')) {
      setError('currency', { message: CURRENCY_LOCKED_MESSAGE })
      return
    }
    for (const [field, message] of Object.entries(error.fieldErrors())) {
      if (isField(field)) setError(field, { message })
    }
  }

  const onSubmit = handleSubmit((values) => {
    const options = { onSuccess: onDone, onError: handleError }
    if (account) {
      const body: AccountUpdate = { name: values.name, type: values.type }
      if (!currencyLocked) body.currency = values.currency
      updateMutation.mutate({ id: account.id, body }, options)
      return
    }
    const exponent = exponents.get(values.currency) ?? 2
    const parsed = parseAmountInput(values.initial_balance, exponent, {
      allowZero: true,
      allowNegative: true,
    })
    if (!parsed.ok) return
    const body: AccountCreate = { ...values, initial_balance: parsed.value }
    createMutation.mutate(body, options)
  })

  const hasFieldError = mutation.error instanceof ApiError && mutation.error.status < 500
  const title = isNew ? 'Nueva cuenta' : 'Editar cuenta'

  return (
    <section
      aria-labelledby="account-form-title"
      className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
    >
      <h2 id="account-form-title" className="mb-4 text-lg font-semibold text-slate-900">
        {title}
      </h2>
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <ProblemAlert
            message={
              mutation.isError && !hasFieldError
                ? 'No se pudo guardar la cuenta. Inténtalo de nuevo.'
                : null
            }
            error={mutation.error}
          />
        </div>
        <FormField id="name" label="Nombre" error={errors.name?.message}>
          <Input
            autoComplete="off"
            {...fieldAria('name', errors.name?.message)}
            {...register('name')}
          />
        </FormField>
        <FormField id="type" label="Tipo" error={errors.type?.message}>
          <Select {...fieldAria('type', errors.type?.message)} {...register('type')}>
            {ACCOUNT_TYPES.map((type) => (
              <option key={type} value={type}>
                {ACCOUNT_TYPE_LABELS[type]}
              </option>
            ))}
          </Select>
        </FormField>
        <FormField
          id="currency"
          label="Moneda"
          error={errors.currency?.message}
          hint={currencyLocked ? CURRENCY_LOCKED_MESSAGE : undefined}
        >
          <Select
            disabled={currencyLocked}
            {...fieldAria(
              'currency',
              errors.currency?.message,
              currencyLocked ? 'hint' : undefined,
            )}
            {...register('currency')}
          >
            {currencyCodes.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </Select>
        </FormField>
        {isNew && (
          <FormField
            id="initial_balance"
            label="Saldo inicial"
            error={errors.initial_balance?.message}
            hint="Usa coma o punto para decimales, sin separador de miles. Puede ser negativo."
          >
            <Input
              inputMode="decimal"
              autoComplete="off"
              {...fieldAria('initial_balance', errors.initial_balance?.message, 'hint')}
              {...register('initial_balance')}
            />
          </FormField>
        )}
        <div className="flex gap-2 sm:col-span-2">
          <Button type="submit" loading={mutation.isPending}>
            Guardar
          </Button>
          <Button variant="secondary" onClick={onDone}>
            Cancelar
          </Button>
        </div>
      </form>
    </section>
  )
}
