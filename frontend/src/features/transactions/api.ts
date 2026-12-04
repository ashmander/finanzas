import { api, unwrap, type Schemas } from '../../api/client'

export type Transaction = Schemas['TransactionOut']
export type LedgerPage = Schemas['LedgerPageOut']
export type LedgerEntry = Schemas['LedgerEntryOut']
export type BalanceAsOf = Schemas['BalanceOut']

export interface LedgerFilter {
  from?: string | undefined
  to?: string | undefined
}
export type TransactionCreate = Schemas['TransactionCreate']
export type Category = Schemas['CategoryOut']
export type CategoryKind = Schemas['CategoryKind']

export function fetchCategories(): Promise<Category[]> {
  return unwrap(api.GET('/api/v1/categories'))
}

export function createCategory(body: { name: string; kind: CategoryKind }): Promise<Category> {
  return unwrap(api.POST('/api/v1/categories', { body }))
}

export function recordTransaction(body: TransactionCreate): Promise<Transaction> {
  return unwrap(api.POST('/api/v1/transactions', { body }))
}

export function voidTransaction(id: string): Promise<Transaction> {
  return unwrap(
    api.POST('/api/v1/transactions/{transaction_id}/void', {
      params: { path: { transaction_id: id } },
    }),
  )
}

export function fetchLedger(
  accountId: string,
  filter: LedgerFilter,
  cursor: string | undefined,
): Promise<LedgerPage> {
  return unwrap(
    api.GET('/api/v1/accounts/{account_id}/transactions', {
      params: {
        path: { account_id: accountId },
        query: {
          ...(filter.from ? { from: filter.from } : {}),
          ...(filter.to ? { to: filter.to } : {}),
          ...(cursor ? { cursor } : {}),
        },
      },
    }),
  )
}

export function fetchBalanceAsOf(accountId: string, asOf: string): Promise<BalanceAsOf> {
  return unwrap(
    api.GET('/api/v1/accounts/{account_id}/balance', {
      params: { path: { account_id: accountId }, query: { as_of: asOf } },
    }),
  )
}
