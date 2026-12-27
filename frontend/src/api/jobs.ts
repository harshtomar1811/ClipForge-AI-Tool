import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'

export type Job = Schemas['JobRead']
export type JobQueue = Schemas['JobQueue']
type JobList = Schemas['JobList']

export const jobsKey = ['jobs'] as const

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

/** The steps of all projects in the given states, newest first. */
export function useProjectJobs(statuses: Job['status'][]) {
  const query = new URLSearchParams({ only_projects: 'true', limit: '50' })
  for (const status of statuses) query.append('status', status)
  return useQuery({
    queryKey: [...jobsKey, 'projects', ...statuses],
    queryFn: ({ signal }) => request<JobList>(`/jobs?${query}`, { signal }),
    // Never stops asking: a new step can start at any time.
    refetchInterval: (state) => pollingInterval(state.state.data?.items) || 3_000,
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

export function useRetryJob() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) => request<Job>(`/jobs/${jobId}/retry`, { method: 'POST' }),
    onSettled: () => client.invalidateQueries({ queryKey: jobsKey }),
  })
}
