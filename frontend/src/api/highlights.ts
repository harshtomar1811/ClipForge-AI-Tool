import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'
import { jobsKey } from '@/api/jobs'
import { projectsKey, type ProjectDetail } from '@/api/projects'

export type Highlights = Schemas['HighlightsRead']
export type HighlightRun = Schemas['RunRead']
export type Candidate = Schemas['CandidateRead']
export type Clip = Schemas['ClipRead']
export type Criterion = Schemas['CriterionRead']
export type Weights = Required<Schemas['Weights']>
export type HighlightOptions = Schemas['HighlightOptions']
export type HighlightRequest = Required<Schemas['HighlightRequest']>

/** The name of the background work, in the list of jobs. */
export const HIGHLIGHTS_STAGE = 'highlights'

const highlightsKey = ['highlights'] as const
const clipsKey = ['clips'] as const

export function useHighlightOptions() {
  return useQuery({
    queryKey: ['highlight-options'],
    queryFn: ({ signal }) => request<HighlightOptions>('/highlights/options', { signal }),
    // You may have just started Ollama.
    staleTime: 0,
  })
}

/** `runId` is null for the newest search. */
export function useHighlights(projectId: string, runId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: [...highlightsKey, projectId, runId],
    queryFn: ({ signal }) =>
      request<Highlights>(`/projects/${projectId}/candidates${runId ? `?run_id=${runId}` : ''}`, {
        signal,
      }),
    enabled,
    // "There are no suggestions yet" is a normal answer for a new project.
    retry: false,
  })
}

export function useClips(projectId: string) {
  return useQuery({
    queryKey: [...clipsKey, projectId],
    queryFn: ({ signal }) => request<Clip[]>(`/projects/${projectId}/clips`, { signal }),
    enabled: projectId !== '',
  })
}

export function useRefreshHighlights(projectId: string) {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: [...highlightsKey, projectId] })
}

export function useFindHighlights(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: HighlightRequest) =>
      request<ProjectDetail>(`/projects/${projectId}/highlights`, { method: 'POST', body }),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: projectsKey }),
        client.invalidateQueries({ queryKey: jobsKey }),
      ]),
  })
}

/** Rank a finished search again. The answer replaces it on the page. */
export function useChangeWeights(projectId: string, runId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: Weights) =>
      request<Highlights>(`/highlights/${runId}/weights`, { method: 'PATCH', body }),
    onSuccess: (changed) =>
      client.setQueriesData<Highlights>({ queryKey: [...highlightsKey, projectId] }, (old) =>
        old?.run.id === changed.run.id ? changed : old,
      ),
  })
}

export type Decision =
  | { action: 'accept'; candidateId: string; title: string }
  | { action: 'reject' | 'restore'; candidateId: string }

/** Accept, reject, or undo either of them. */
export function useDecide(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (decision: Decision) =>
      request<Candidate>(`/candidates/${decision.candidateId}/${decision.action}`, {
        method: 'POST',
        body: decision.action === 'accept' ? { title: decision.title } : undefined,
      }),
    onSuccess: (changed) => {
      client.setQueriesData<Highlights>({ queryKey: [...highlightsKey, projectId] }, (old) =>
        old
          ? {
              ...old,
              candidates: old.candidates.map((item) => (item.id === changed.id ? changed : item)),
            }
          : old,
      )
      return client.invalidateQueries({ queryKey: [...clipsKey, projectId] })
    },
  })
}
