import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'

export type SystemReport = Schemas['SystemReport']
export type SystemCheck = Schemas['SystemCheck']
export type CheckStatus = Schemas['CheckStatus']

const systemKey = ['system'] as const

/** The state of every part of the application, checked again every 10 seconds. */
export function useSystemReport() {
  return useQuery({
    queryKey: systemKey,
    queryFn: ({ signal }) => request<SystemReport>('/system', { signal }),
    refetchInterval: 10_000,
  })
}

/** Runs all checks again, including the encoder test that is normally remembered. */
export function useRefreshSystem() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => request<SystemReport>('/system?refresh=true'),
    onSuccess: (report) => client.setQueryData(systemKey, report),
  })
}
