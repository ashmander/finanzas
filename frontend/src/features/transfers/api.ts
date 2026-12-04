import { api, unwrap, type Schemas } from '../../api/client'

export type Transfer = Schemas['TransferOut']
export type TransferCreate = Schemas['TransferCreate']

export function createTransfer(body: TransferCreate): Promise<Transfer> {
  return unwrap(api.POST('/api/v1/transfers', { body }))
}

export function voidTransfer(id: string): Promise<Transfer> {
  return unwrap(
    api.POST('/api/v1/transfers/{transfer_id}/void', { params: { path: { transfer_id: id } } }),
  )
}
