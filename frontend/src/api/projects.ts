import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'

export type Project = Schemas['ProjectRead']
export type ProjectDetail = Schemas['ProjectDetail']
export type ProjectStatus = Schemas['ProjectStatus']
export type ProjectSummary = Schemas['ProjectSummary']
export type ProjectStep = Schemas['StepRead']
export type Asset = Schemas['AssetRead']
export type SourceOptions = Schemas['SourceOptions']
export type LinkImport = Schemas['LinkImport']
type ProjectList = Schemas['ProjectList']

export const projectsKey = ['projects'] as const
const jobsKey = ['jobs'] as const

const FAST = 1_000
const SLOW = 3_000

/** The address of a project file, for players, pictures and downloads. */
export function mediaUrl(assetId: string, { download = false } = {}) {
  return `/api/v1/media/${assetId}/file${download ? '?download=true' : ''}`
}

export function useProjects({
  search = '',
  status = '',
  limit = 12,
  offset = 0,
}: { search?: string; status?: ProjectStatus | ''; limit?: number; offset?: number } = {}) {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  if (search) query.set('search', search)
  if (status) query.set('status', status)
  return useQuery({
    queryKey: [...projectsKey, 'list', { search, status, limit, offset }],
    queryFn: ({ signal }) => request<ProjectList>(`/projects?${query}`, { signal }),
    // The old list stays while a new search is loading, so the page does not jump.
    placeholderData: keepPreviousData,
    refetchInterval: (state) =>
      state.state.data?.items.some((project) => project.status === 'processing') ? SLOW : false,
  })
}

export function useProject(projectId: string) {
  return useQuery({
    queryKey: [...projectsKey, 'one', projectId],
    queryFn: ({ signal }) => request<ProjectDetail>(`/projects/${projectId}`, { signal }),
    refetchInterval: (state) => (state.state.data?.status === 'processing' ? FAST : false),
  })
}

export function useProjectSummary() {
  return useQuery({
    queryKey: [...projectsKey, 'summary'],
    queryFn: ({ signal }) => request<ProjectSummary>('/projects/summary', { signal }),
    refetchInterval: (state) => (state.state.data?.processing ? SLOW : false),
  })
}

export function useSourceOptions() {
  return useQuery({
    queryKey: ['source-options'],
    queryFn: ({ signal }) => request<SourceOptions>('/projects/source-options', { signal }),
  })
}

/** Every change ends the same way: load projects and jobs again. */
function useProjectChange<Input, Result>(change: (input: Input) => Promise<Result>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: change,
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: projectsKey }),
        client.invalidateQueries({ queryKey: jobsKey }),
      ]),
  })
}

export function useImportLink() {
  return useProjectChange((body: LinkImport) =>
    request<ProjectDetail>('/projects/import-link', { method: 'POST', body }),
  )
}

export function useRenameProject(projectId: string) {
  return useProjectChange((title: string) =>
    request<ProjectDetail>(`/projects/${projectId}`, { method: 'PATCH', body: { title } }),
  )
}

export function usePrepareProject(projectId: string) {
  return useProjectChange(() =>
    request<ProjectDetail>(`/projects/${projectId}/prepare`, { method: 'POST' }),
  )
}

export function useCancelProject(projectId: string) {
  return useProjectChange(() =>
    request<ProjectDetail>(`/projects/${projectId}/cancel`, { method: 'POST' }),
  )
}

export function useDeleteProject() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (projectId: string) =>
      request<null>(`/projects/${projectId}`, { method: 'DELETE' }),
    // Not "one": the page of the deleted project would ask for it again.
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: [...projectsKey, 'list'] }),
        client.invalidateQueries({ queryKey: [...projectsKey, 'summary'] }),
        client.invalidateQueries({ queryKey: jobsKey }),
      ]),
  })
}
