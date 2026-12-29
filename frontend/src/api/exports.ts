import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, request, toApiError, type Schemas } from '@/api/client'
import { jobsKey } from '@/api/jobs'
import { projectsKey } from '@/api/projects'

export type ClipEdit = Schemas['ClipEdit']
/** What you decide about a clip. The API always answers with a beginning and an end. */
export type Choices = Required<Omit<Schemas['EditChoices'], 'start_ms' | 'end_ms'>> & {
  start_ms: number
  end_ms: number
}
export type Plan = Schemas['PlanRead']
export type Cut = Schemas['CutRead']
export type Render = Schemas['RenderRead']
export type RenderSettings = Required<Omit<Schemas['RenderRequest'], 'choices' | 'version'>>
export type CaptionTemplate = Schemas['TemplateRead']
export type BatchAnswer = Schemas['BatchAnswer']

/** The name of the background work, in the list of jobs. */
export const RENDER_STAGE = 'render'

export const editsKey = ['edits'] as const
export const captionTemplatesKey = ['caption-templates'] as const
const rendersKey = ['renders'] as const

export function isRunning(render: Render) {
  return render.status === 'pending' || render.status === 'processing'
}

/** Your choices, the plan and the exports of one clip. */
export function useClipEdit(clipId: string) {
  return useQuery({
    queryKey: [...editsKey, clipId],
    queryFn: ({ signal }) => request<ClipEdit>(`/clips/${clipId}`, { signal }),
    refetchInterval: (state) => (state.state.data?.renders.some(isRunning) ? 1_000 : false),
    // An old copy would have an old number, and saving would look like a conflict.
    refetchOnMount: 'always',
  })
}

/** What these choices would give. Nothing is saved. */
export function usePlan(clipId: string, choices: Choices, isEnabled: boolean) {
  return useQuery({
    queryKey: ['plan', clipId, choices],
    queryFn: ({ signal }) =>
      request<Plan>(`/clips/${clipId}/plan`, { method: 'POST', body: choices, signal }),
    placeholderData: keepPreviousData,
    enabled: isEnabled,
    retry: false,
  })
}

/** One picture of the finished clip, drawn by FFmpeg with the real settings. */
export function usePicture(clipId: string, choices: Choices, timeMs: number, isEnabled = true) {
  return useQuery({
    enabled: isEnabled,
    queryKey: ['picture', clipId, choices, timeMs],
    queryFn: async ({ signal }) => {
      const response = await fetch(`/api/v1/clips/${clipId}/preview-frame`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ choices, time_ms: timeMs }),
        signal,
      })
      if (response.ok) {
        return asAddress(new Blob([await response.arrayBuffer()], { type: 'image/jpeg' }))
      }
      throw toApiError(response.status, await response.json().catch(() => null))
    },
    placeholderData: keepPreviousData,
    // The transcript or the frame may have changed since the last visit.
    staleTime: 60_000,
    gcTime: 60_000,
    retry: false,
  })
}

/** The picture itself, written as an address. An <img> can show it, and nothing stays open. */
function asAddress(data: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result as string)
    reader.onerror = () => reject(new Error('The picture could not be read.'))
    reader.readAsDataURL(data)
  })
}

export function useCaptionTemplates() {
  return useQuery({
    queryKey: captionTemplatesKey,
    queryFn: ({ signal }) => request<CaptionTemplate[]>('/caption-templates', { signal }),
  })
}

/** One export, also an old one that no list shows any more. */
export function useRender(renderId: string | null) {
  return useQuery({
    queryKey: [...rendersKey, 'one', renderId],
    queryFn: ({ signal }) => request<Render>(`/renders/${renderId}`, { signal }),
    enabled: renderId !== null,
    retry: false,
  })
}

/** All exports of a project. */
export function useRenders(projectId: string, isEnabled = true) {
  return useQuery({
    queryKey: [...rendersKey, projectId],
    queryFn: ({ signal }) => request<Render[]>(`/projects/${projectId}/renders`, { signal }),
    refetchInterval: (state) => (state.state.data?.some(isRunning) ? 1_000 : false),
    enabled: isEnabled,
  })
}

/** After every change to exports, these lists are out of date. */
function useRefresh() {
  const client = useQueryClient()
  return () =>
    Promise.all(
      [editsKey, rendersKey, projectsKey, jobsKey].map((queryKey) =>
        client.invalidateQueries({ queryKey }),
      ),
    )
}

export function useSaveChoices(clipId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (choices: Choices) =>
      request<ClipEdit>(`/clips/${clipId}/versions`, { method: 'POST', body: choices }),
    onSuccess: (edit) => client.setQueryData<ClipEdit>([...editsKey, clipId], edit),
  })
}

export function useRenderClip(clipId: string) {
  return useMutation({
    mutationFn: (body: RenderSettings & { choices: Choices }) =>
      request<Render>(`/clips/${clipId}/render`, { method: 'POST', body }),
    onSettled: useRefresh(),
  })
}

export function useRenderMany() {
  return useMutation({
    mutationFn: (clipIds: string[]) =>
      request<BatchAnswer>('/renders/batch', { method: 'POST', body: { clip_ids: clipIds } }),
    onSettled: useRefresh(),
  })
}

export function useDeleteRender() {
  return useMutation({
    mutationFn: (renderId: string) => request<null>(`/renders/${renderId}`, { method: 'DELETE' }),
    onSettled: useRefresh(),
  })
}

export function renderUrl(renderId: string, { download = false } = {}) {
  return `/api/v1/renders/${renderId}/file${download ? '?download=true' : ''}`
}

export function isNotFramed(error: Error | null) {
  return error instanceof ApiError && error.code === 'not_framed'
}
