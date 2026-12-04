import { useMemo, useState, type SyntheticEvent } from 'react'

import { Button } from '../../components/Button'
import { fieldAria } from '../../components/fieldAria'
import { FormField } from '../../components/FormField'
import { Input, Select } from '../../components/Input'
import { ProblemAlert } from '../../components/ProblemAlert'
import { parseAmountInput } from '../../lib/money'
import type { Account } from '../accounts/api'
import { useCurrencies } from '../accounts/hooks'
import { useCategories, useRecordTransaction } from '../transactions/hooks'
import {
  DESCRIPTION_REQUIRED_MESSAGE,
  FUTURE_DATE_MESSAGE,
  transactionFieldErrors,
  type TransactionField,
} from '../transactions/messages'
import type { VoiceDraftResult } from './api'
import { MISSING_FIELD_MESSAGES, MISSING_FIELDS_HINT, NOTICE_MESSAGES } from './messages'

interface VoiceDraftFormProps {
  result: VoiceDraftResult
  accounts: Account[]
  today: string
  onConfirmed: (message: string) => void
  onDiscard: () => void
}

interface Values {
  kind: 'expense' | 'income'
  account_id: string
  amount: string
  transaction_date: string
  category_id: string
  description: string
}

const KINDS = [
  { value: 'expense', label: 'Gasto' },
  { value: 'income', label: 'Ingreso' },
] as const

/** Editable draft of an income/expense (spec US1). Nothing is saved until "Confirmar". */
export function VoiceDraftForm({
  result,
  accounts,
  today,
  onConfirmed,
  onDiscard,
}: VoiceDraftFormProps) {
  const { draft } = result
  const { data: currencies = [] } = useCurrencies()
  const { data: categories = [] } = useCategories()
  const recordMutation = useRecordTransaction()
  const [values, setValues] = useState<Values>(() => ({
    kind: draft.kind === 'income' ? 'income' : 'expense',
    account_id: draft.account_id ?? '',
    amount: draft.amount ?? '',
    transaction_date: draft.transaction_date,
    category_id: draft.category_id ?? '',
    description: draft.description ?? '',
  }))
  const [errors, setErrors] = useState<Partial<Record<TransactionField, string>>>(() => {
    const missing = new Set(draft.missing_fields)
    return {
      ...(missing.has('account') ? { account_id: MISSING_FIELD_MESSAGES.account } : {}),
      ...(missing.has('amount') ? { amount: MISSING_FIELD_MESSAGES.amount } : {}),
    }
  })

  const exponentOf = useMemo(() => {
    const exponents = new Map(currencies.map((c) => [c.code, c.exponent]))
    return (accountId: string) => {
      const currency = accounts.find((a) => a.id === accountId)?.currency ?? ''
      return exponents.get(currency) ?? 2
    }
  }, [accounts, currencies])
  const kindCategories = categories.filter((c) => c.kind === values.kind)
  const notices = draft.notices.filter((n) => n !== 'future_date' && n !== 'invalid_amount')
  // Required fields the user still has to fill: confirming stays blocked until then (US3-1).
  const incomplete = !values.account_id || !values.amount.trim()

  const set = <K extends keyof Values>(field: K, value: Values[K]) => {
    setValues((current) => ({
      ...current,
      [field]: value,
      ...(field === 'kind' ? { category_id: '' } : {}),
    }))
    setErrors((current) => ({ ...current, [field]: undefined }))
  }

  const validate = (): string | null => {
    const found: Partial<Record<TransactionField, string>> = {}
    if (!values.account_id) found.account_id = 'Elige una cuenta'
    const parsed = parseAmountInput(values.amount, exponentOf(values.account_id))
    if (!parsed.ok) found.amount = parsed.error
    if (!values.transaction_date) found.transaction_date = 'Ingresa una fecha'
    else if (values.transaction_date > today) found.transaction_date = FUTURE_DATE_MESSAGE
    if (!values.category_id && !values.description.trim()) {
      found.description = DESCRIPTION_REQUIRED_MESSAGE
    }
    setErrors(found)
    return Object.keys(found).length === 0 && parsed.ok ? parsed.value : null
  }

  const onSubmit = (event: SyntheticEvent) => {
    event.preventDefault()
    const amount = validate()
    if (amount === null) return
    const description = values.description.trim()
    recordMutation.mutate(
      {
        account_id: values.account_id,
        kind: values.kind,
        amount,
        transaction_date: values.transaction_date,
        ...(description ? { description } : {}),
        ...(values.category_id ? { category_id: values.category_id } : {}),
      },
      {
        onSuccess: () => {
          onConfirmed('Movimiento registrado')
        },
        onError: (error) => {
          setErrors(transactionFieldErrors(error))
        },
      },
    )
  }

  const unexpectedError =
    recordMutation.isError && Object.keys(transactionFieldErrors(recordMutation.error)).length === 0

  return (
    <form
      noValidate
      onSubmit={onSubmit}
      aria-labelledby="voice-draft-title"
      className="grid gap-4 rounded-lg border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2"
    >
      <div className="flex flex-col gap-2 sm:col-span-2">
        <h2 id="voice-draft-title" className="text-lg font-semibold text-slate-900">
          Revisa y confirma
        </h2>
        <p className="text-sm text-slate-600">
          Entendí: <q className="text-slate-900">{result.transcript}</q>
        </p>
        {notices.map((notice) => (
          <p key={notice} className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
            {NOTICE_MESSAGES[notice]}
          </p>
        ))}
        {incomplete && <p className="text-sm text-slate-600">{MISSING_FIELDS_HINT}</p>}
        <ProblemAlert
          message={
            unexpectedError ? 'No se pudo registrar el movimiento. Inténtalo de nuevo.' : null
          }
        />
      </div>
      <fieldset className="flex gap-4 sm:col-span-2">
        <legend className="mb-1 text-sm font-medium text-slate-800">Tipo</legend>
        {KINDS.map((option) => (
          <label key={option.value} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="kind"
              value={option.value}
              checked={values.kind === option.value}
              onChange={() => {
                set('kind', option.value)
              }}
            />
            {option.label}
          </label>
        ))}
      </fieldset>
      <FormField id="account_id" label="Cuenta" error={errors.account_id}>
        <Select
          {...fieldAria('account_id', errors.account_id)}
          value={values.account_id}
          onChange={(e) => {
            set('account_id', e.target.value)
          }}
        >
          <option value="">Elige una cuenta</option>
          {accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} ({a.currency})
            </option>
          ))}
        </Select>
      </FormField>
      <FormField id="amount" label="Monto" error={errors.amount}>
        <Input
          inputMode="decimal"
          autoComplete="off"
          {...fieldAria('amount', errors.amount)}
          value={values.amount}
          onChange={(e) => {
            set('amount', e.target.value)
          }}
        />
      </FormField>
      <FormField id="transaction_date" label="Fecha" error={errors.transaction_date}>
        <Input
          type="date"
          max={today}
          {...fieldAria('transaction_date', errors.transaction_date)}
          value={values.transaction_date}
          onChange={(e) => {
            set('transaction_date', e.target.value)
          }}
        />
      </FormField>
      <FormField id="category_id" label="Categoría" error={errors.category_id}>
        <Select
          {...fieldAria('category_id', errors.category_id)}
          value={values.category_id}
          onChange={(e) => {
            set('category_id', e.target.value)
          }}
        >
          <option value="">Sin categoría</option>
          {kindCategories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
      </FormField>
      <div className="sm:col-span-2">
        <FormField id="description" label="Descripción" error={errors.description}>
          <Input
            autoComplete="off"
            {...fieldAria('description', errors.description)}
            value={values.description}
            onChange={(e) => {
              set('description', e.target.value)
            }}
          />
        </FormField>
      </div>
      <div className="flex gap-3 sm:col-span-2">
        <Button type="submit" loading={recordMutation.isPending} disabled={incomplete}>
          Confirmar
        </Button>
        <Button variant="secondary" onClick={onDiscard} disabled={recordMutation.isPending}>
          Descartar
        </Button>
      </div>
    </form>
  )
}
