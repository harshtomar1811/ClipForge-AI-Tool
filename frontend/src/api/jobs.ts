import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'

export type Job = Schemas['JobRead']
export type JobQueue = Schemas['JobQueue']
type JobList = Schemas['JobList']

const jobsKey = ['jobs'] as const

export function isActive(job: Job) {
  return job.status === 'pending' || job.status === 'processing'
}

/** How long to wait before asking for jobs again. `false` means stop asking. */
export function pollingInterval(jobs: Job[] | undefined): number | false {
  const active = jobs?.filter(isActive) ?? []
  if (active.length === 0) return false
  // You are watching the button you just pressed, so answer faster.
  return active.some((job) => job.cancel_requested) ? 500 : 2_000
}

/** The newest self-tests. Keeps itself up to date while one is waiting or running. */
export function useSelfTests() {
  return useQuery({
    queryKey: [...jobsKey, 'self_test'],
    queryFn: ({ signal }) => request<JobList>('/jobs?stage=self_test&limit=5', { signal }),
    refetchInterval: (query) => pollingInterval(query.state.data?.items),
  })
}

export function useStartSelfTest() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (queue: JobQueue) =>
      request<Job>('/jobs/self-test', { method: 'POST', body: { queue, duration_seconds: 10 } }),
    // Also after an error: a job that could not be queued appears in the list.
    onSettled: () => client.invalidateQueries({ queryKey: jobsKey }),
  })
}

export function useCancelJob() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) => request<Job>(`/jobs/${jobId}/cancel`, { method: 'POST' }),
    onSettled: () => client.invalidateQueries({ queryKey: jobsKey }),
  })
}
