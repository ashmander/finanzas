import { useQuery } from '@tanstack/react-query'

import { api, unwrap, type Schemas } from '../../api/client'

export type DataPolicy = Schemas['DataPolicyOut']

export const dataPolicyQueryKey = ['legal', 'data-policy'] as const

/** Current data policy (public): its version is the one the user accepts (spec 004 FR-016). */
export async function fetchDataPolicy(): Promise<DataPolicy> {
  return unwrap(api.GET('/api/v1/legal/data-policy'))
}

export function useDataPolicy() {
  return useQuery({ queryKey: dataPolicyQueryKey, queryFn: fetchDataPolicy })
}
