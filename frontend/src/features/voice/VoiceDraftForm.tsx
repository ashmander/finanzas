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
import { useCreateTransfer } from '../transfers/hooks'
import {
  DESTINATION_REQUIRED_MESSAGE,
  SOURCE_REQUIRED_MESSAGE,
  transferFieldErrors,
  type TransferField,
} from '../transfers/messages'
import type { VoiceDraftResult } from './api'
import { correctedFields } from './corrections'
import { useRecordVoiceOutcome } from './hooks'
import { MISSING_FIELD_MESSAGES, MISSING_FIELDS_HINT, NOTICE_MESSAGES } from './messages'

interface VoiceDraftFormProps {
  result: VoiceDraftResult
  accounts: Account[]
  today: string
  onConfirmed: (message: string) => void
  onDiscard: () => void
}

type Kind = 'expense' | 'income' | 'transfer'

interface Values {
  kind: Kind
  account_id: string
  from_account_id: string
  to_account_id: string
  amount: string
  transaction_date: string
  category_id: string
  description: string
}

type Field = TransactionField | TransferField
type Errors = Partial<Record<Field, string | undefined>>

const KINDS = [
  { value: 'expense', label: 'Gasto' },
  { value: 'income', label: 'Ingreso' },
  { value: 'transfer', label: 'Transferencia' },
] as const

/** Notices the form already turns into field errors or field resets. */
const FIELD_NOTICES = new Set(['future_date', 'invalid_amount'])

function initialErrors(missingFields: VoiceDraftResult['draft']['missing_fields']): Errors {
  const missing = new Set(missingFields)
  const errors: Errors = {}
  if (missing.has('account')) errors.account_id = MISSING_FIELD_MESSAGES.account
  if (missing.has('from_account')) errors.from_account_id = MISSING_FIELD_MESSAGES.from_account
  if (missing.has('to_account')) errors.to_account_id = MISSING_FIELD_MESSAGES.to_account
  if (missing.has('amount')) errors.amount = MISSING_FIELD_MESSAGES.amount
  return errors
}

/**
 * Editable draft of an expense, income (spec US1) or transfer (US2). Nothing is saved until
 * "Confirmar", which goes through the same endpoints as manual entry (they revalidate all).
 */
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
  const transferMutation = useCreateTransfer()
  const outcomeMutation = useRecordVoiceOutcome()
  const [values, setValues] = useState<Values>(() => ({
    kind: draft.kind ?? 'expense',
    // Switching kind keeps the account the note named.
    account_id: draft.account_id ?? draft.from_account_id ?? '',
    from_account_id: draft.from_account_id ?? draft.account_id ?? '',
    to_account_id: draft.to_account_id ?? '',
    amount: draft.amount ?? '',
    transaction_date: draft.transaction_date,
    category_id: draft.category_id ?? '',
    description: draft.description ?? '',
  }))
  const [errors, setErrors] = useState<Errors>(() => initialErrors(draft.missing_fields))

  const byId = useMemo(() => new Map(accounts.map((a) => [a.id, a])), [accounts])
  const exponentOf = useMemo(() => {
    const exponents = new Map(currencies.map((c) => [c.code, c.exponent]))
    return (accountId: string) => exponents.get(byId.get(accountId)?.currency ?? '') ?? 2
  }, [byId, currencies])

  const isTransfer = values.kind === 'transfer'
  const source = byId.get(values.from_account_id)
  // FR-010 of 001: only other accounts in the same currency are valid destinations.
  const destinations = accounts.filter(
    (a) => a.id !== values.from_account_id && a.currency === source?.currency,
  )
  const kindCategories = categories.filter((c) => c.kind === values.kind)
  const notices = draft.notices.filter((n) => !FIELD_NOTICES.has(n))
  // Required fields the user still has to fill: confirming stays blocked until then (US3-1).
  const incomplete =
    !values.amount.trim() ||
    (isTransfer ? !values.from_account_id || !values.to_account_id : !values.account_id)
  const mutation = isTransfer ? transferMutation : recordMutation

  const set = <K extends keyof Values>(field: K, value: Values[K]) => {
    setValues((current) => {
      const next = { ...current, [field]: value }
      if (field === 'kind') next.category_id = ''
      if (field === 'from_account_id') {
        const destination = byId.get(next.to_account_id)
        const from = byId.get(next.from_account_id)
        if (destination?.id === from?.id || destination?.currency !== from?.currency) {
          next.to_account_id = ''
        }
      }
      return next
    })
    setErrors((current) => ({
      ...current,
      [field]: undefined,
      // A new source changes the valid destinations: show their hint, not a stale error.
      ...(field === 'from_account_id' ? { to_account_id: undefined } : {}),
    }))
  }

  const validate = (): string | null => {
    const found: Errors = {}
    const amountAccount = isTransfer ? values.from_account_id : values.account_id
    if (isTransfer) {
      if (!values.from_account_id) found.from_account_id = SOURCE_REQUIRED_MESSAGE
      if (!values.to_account_id) found.to_account_id = DESTINATION_REQUIRED_MESSAGE
    } else {
      if (!values.account_id) found.account_id = MISSING_FIELD_MESSAGES.account
      if (!values.category_id && !values.description.trim()) {
        found.description = DESCRIPTION_REQUIRED_MESSAGE
      }
    }
    const parsed = parseAmountInput(values.amount, exponentOf(amountAccount))
    if (!parsed.ok) found.amount = parsed.error
    if (!values.transaction_date) found.transaction_date = 'Ingresa una fecha'
    else if (values.transaction_date > today) found.transaction_date = FUTURE_DATE_MESSAGE
    setErrors(found)
    return Object.keys(found).length === 0 && parsed.ok ? parsed.value : null
  }

  /** Telemetry: report which fields were corrected, after the entry is saved (FR-012). */
  const reportConfirmed = (amount: string) => {
    outcomeMutation.mutate({
      noteId: result.note_id,
      outcome: 'confirmed',
      correctedFields: correctedFields(draft, {
        kind: values.kind,
        account_id: isTransfer ? values.from_account_id : values.account_id,
        to_account_id: values.to_account_id,
        amount,
        transaction_date: values.transaction_date,
        description: values.description,
        category_id: values.category_id,
      }),
    })
  }

  const discard = () => {
    outcomeMutation.mutate({ noteId: result.note_id, outcome: 'discarded', correctedFields: [] })
    onDiscard()
  }

  const onSubmit = (event: SyntheticEvent) => {
    event.preventDefault()
    const amount = validate()
    if (amount === null) return
    const description = values.description.trim()
    const optionalDescription = description ? { description } : {}

    if (isTransfer) {
      transferMutation.mutate(
        {
          from_account_id: values.from_account_id,
          to_account_id: values.to_account_id,
          amount,
          transaction_date: values.transaction_date,
          ...optionalDescription,
        },
        {
          onSuccess: () => {
            reportConfirmed(amount)
            onConfirmed('Transferencia registrada')
          },
          onError: (error) => {
            setErrors(transferFieldErrors(error))
          },
        },
      )
      return
    }
    recordMutation.mutate(
      {
        account_id: values.account_id,
        kind: values.kind === 'income' ? 'income' : 'expense',
        amount,
        transaction_date: values.transaction_date,
        ...optionalDescription,
        ...(values.category_id ? { category_id: values.category_id } : {}),
      },
      {
        onSuccess: () => {
          reportConfirmed(amount)
          onConfirmed('Movimiento registrado')
        },
        onError: (error) => {
          setErrors(transactionFieldErrors(error))
        },
      },
    )
  }

  const fieldErrorsOf = isTransfer ? transferFieldErrors : transactionFieldErrors
  const unexpectedError =
    mutation.isError && Object.keys(fieldErrorsOf(mutation.error)).length === 0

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
            unexpectedError
              ? `No se pudo registrar ${isTransfer ? 'la transferencia' : 'el movimiento'}. Inténtalo de nuevo.`
              : null
          }
          error={mutation.error}
        />
      </div>
      <fieldset className="flex flex-wrap gap-4 sm:col-span-2">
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
      {isTransfer ? (
        <>
          <FormField id="from_account_id" label="Origen" error={errors.from_account_id}>
            <Select
              {...fieldAria('from_account_id', errors.from_account_id)}
              value={values.from_account_id}
              onChange={(e) => {
                set('from_account_id', e.target.value)
              }}
            >
              <option value="">{SOURCE_REQUIRED_MESSAGE}</option>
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
            error={errors.to_account_id}
            hint={
              source && destinations.length === 0
                ? `No tienes otra cuenta activa en ${source.currency}.`
                : undefined
            }
          >
            <Select
              {...fieldAria(
                'to_account_id',
                errors.to_account_id,
                source && destinations.length === 0 ? 'hint' : undefined,
              )}
              value={values.to_account_id}
              onChange={(e) => {
                set('to_account_id', e.target.value)
              }}
            >
              <option value="">{DESTINATION_REQUIRED_MESSAGE}</option>
              {destinations.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} ({a.currency})
                </option>
              ))}
            </Select>
          </FormField>
        </>
      ) : (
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
      )}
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
      {!isTransfer && (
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
      )}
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
        <Button type="submit" loading={mutation.isPending} disabled={incomplete}>
          Confirmar
        </Button>
        <Button variant="secondary" onClick={discard} disabled={mutation.isPending}>
          Descartar
        </Button>
      </div>
    </form>
  )
}
