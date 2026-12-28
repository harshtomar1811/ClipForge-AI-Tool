import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'
import { jobsKey } from '@/api/jobs'
import { projectsKey, type ProjectDetail } from '@/api/projects'

export type Crop = Schemas['CropRead']
export type Part = Schemas['PartRead']
export type Layout = Schemas['Layout']
export type FaceTrack = Schemas['FaceRead']
export type CropWindow = Schemas['Window']
export type PartChange = Schemas['PartChange']

/** The names of the background work, in the list of jobs. */
export const FRAMING_STAGE = 'framing'
export const CHECK_VIDEO_STAGE = 'check_video'

const cropsKey = ['crops'] as const
const clipsKey = ['clips'] as const

export function useCrop(clipId: string) {
  return useQuery({
    queryKey: [...cropsKey, clipId],
    queryFn: ({ signal }) => request<Crop>(`/clips/${clipId}/crop`, { signal }),
    // "This clip has no vertical frame yet" is a normal answer.
    retry: false,
  })
}

/** After background work on clips: their frames and the list of clips are out of date. */
export function useRefreshCrops() {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: cropsKey }),
      client.invalidateQueries({ queryKey: clipsKey }),
    ])
}

/** Starts background work. Afterwards, projects and jobs are loaded again. */
function useStart<Input = void>(address: (input: Input) => string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: Input) => request<ProjectDetail>(address(input), { method: 'POST' }),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: projectsKey }),
        client.invalidateQueries({ queryKey: jobsKey }),
      ]),
  })
}

export function useFrameClip() {
  return useStart((clipId: string) => `/clips/${clipId}/reframe`)
}

export function useFrameAllClips(projectId: string) {
  return useStart(() => `/projects/${projectId}/reframe`)
}

export function useMakeCheckVideo(clipId: string) {
  return useStart(() => `/clips/${clipId}/check-video`)
}

export function checkVideoUrl(clipId: string, { download = false } = {}) {
  return `/api/v1/clips/${clipId}/check-video/file${download ? '?download=true' : ''}`
}

export type PartAction =
  | ({ action: 'layout' } & PartChange)
  | { action: 'cut'; part_id: string; time_ms: number }
  | { action: 'check'; part_id: string; is_checked: boolean }
  | { action: 'reset'; part_id: string }

function send(clipId: string, change: PartAction) {
  switch (change.action) {
    case 'layout': {
      const { action: _, ...body } = change
      return request<Crop>(`/clips/${clipId}/crop`, { method: 'PUT', body })
    }
    case 'cut':
      return request<Crop>(`/crop-parts/${change.part_id}/cut`, {
        method: 'POST',
        body: { time_ms: change.time_ms },
      })
    case 'check':
      return request<Crop>(`/crop-parts/${change.part_id}/check`, {
        method: 'POST',
        body: { is_checked: change.is_checked },
      })
    case 'reset':
      return request<Crop>(`/crop-parts/${change.part_id}/reset`, { method: 'POST' })
  }
}

/** Every change answers with the complete new frame. */
export function useChangePart(clipId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (change: PartAction) => send(clipId, change),
    onSuccess: (crop) => {
      client.setQueryData<Crop>([...cropsKey, clipId], crop)
      return client.invalidateQueries({ queryKey: clipsKey })
    },
  })
}
