import type { Schemas } from '../../api/client'
import type { VoiceDraft } from './api'

/** data-model.md › CorrectableField (spec 003): names only, never values. */
export type CorrectableField = Schemas['VoiceDraftOutcomeIn']['corrected_fields'][number]

/** What the user confirmed. For a transfer `account_id` is the source. */
export interface SubmittedEntry {
  kind: 'expense' | 'income' | 'transfer'
  account_id: string
  to_account_id: string
  amount: string
  transaction_date: string
  description: string
  category_id: string
}

/** "50000.00" and "50000" are the same amount: compare without trailing decimal zeros. */
function sameAmount(a: string, b: string): boolean {
  const canonical = (value: string) => {
    const [integer = '', fraction = ''] = value.trim().replace(',', '.').split('.')
    const decimals = fraction.replace(/0+$/, '')
    return `${integer.replace(/^0+(?=\d)/, '')}${decimals ? `.${decimals}` : ''}`
  }
  return canonical(a) === canonical(b)
}

/**
 * Fields the user changed with respect to the voice draft, in a fixed order and without
 * repetitions (data-model.md › VoiceDraftOutcome.corrected_fields). Pure: easy to test.
 */
export function correctedFields(draft: VoiceDraft, submitted: SubmittedEntry): CorrectableField[] {
  const draftIsTransfer = draft.kind === 'transfer'
  const isTransfer = submitted.kind === 'transfer'
  const draftAccount = (draftIsTransfer ? draft.from_account_id : draft.account_id) ?? ''
  const draftDestination = draft.to_account_id ?? ''
  const changed: Record<CorrectableField, boolean> = {
    kind: (draft.kind ?? '') !== submitted.kind,
    account: draftAccount !== submitted.account_id,
    to_account: draftDestination !== (isTransfer ? submitted.to_account_id : ''),
    amount: !sameAmount(draft.amount ?? '', submitted.amount),
    date: draft.transaction_date !== submitted.transaction_date,
    description: (draft.description ?? '').trim() !== submitted.description.trim(),
    category: (draft.category_id ?? '') !== (isTransfer ? '' : submitted.category_id),
  }
  return (Object.keys(changed) as CorrectableField[]).filter((field) => changed[field])
}
