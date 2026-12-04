import { api, unwrap, type Schemas } from '../../api/client'

export type Account = Schemas['AccountOut']
export type AccountType = Schemas['AccountType']
export type AccountCreate = Schemas['AccountCreate']
export type AccountUpdate = Schemas['AccountUpdate']
export type Currency = Schemas['CurrencyOut']
export type AccountStatusFilter = 'active' | 'archived' | 'all'

export function fetchAccounts(status: AccountStatusFilter): Promise<Account[]> {
  return unwrap(api.GET('/api/v1/accounts', { params: { query: { status } } }))
}

export function fetchAccount(id: string): Promise<Account> {
  return unwrap(api.GET('/api/v1/accounts/{account_id}', { params: { path: { account_id: id } } }))
}

export function fetchCurrencies(): Promise<Currency[]> {
  return unwrap(api.GET('/api/v1/currencies'))
}

export function createAccount(body: AccountCreate): Promise<Account> {
  return unwrap(api.POST('/api/v1/accounts', { body }))
}

export function updateAccount(id: string, body: AccountUpdate): Promise<Account> {
  return unwrap(
    api.PATCH('/api/v1/accounts/{account_id}', { params: { path: { account_id: id } }, body }),
  )
}

export function archiveAccount(id: string): Promise<Account> {
  return unwrap(
    api.POST('/api/v1/accounts/{account_id}/archive', { params: { path: { account_id: id } } }),
  )
}

export function unarchiveAccount(id: string): Promise<Account> {
  return unwrap(
    api.POST('/api/v1/accounts/{account_id}/unarchive', { params: { path: { account_id: id } } }),
  )
}
