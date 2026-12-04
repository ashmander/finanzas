import { api, unwrap, type Schemas } from '../../api/client'

export type Transaction = Schemas['TransactionOut']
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
