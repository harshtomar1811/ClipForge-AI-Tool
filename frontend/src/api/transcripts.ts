import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'
import { jobsKey } from '@/api/jobs'
import { projectsKey, type ProjectDetail } from '@/api/projects'

export type Transcript = Schemas['TranscriptRead']
export type Segment = Schemas['SegmentRead']
export type Word = Schemas['WordRead']
export type Mark = Schemas['Mark']
export type Speaker = Schemas['SpeakerRead']
export type RunReport = Schemas['RunReport']
export type TranscriptRequest = Required<Schemas['TranscriptRequest']>
export type LanguageChoice = TranscriptRequest['language']
type SegmentUpdate = Schemas['SegmentUpdate']
type SegmentChanged = Schemas['SegmentChanged']
type ExportFormat = Schemas['ExportFormat']

const transcriptsKey = ['transcripts'] as const

export const LANGUAGES: Record<LanguageChoice, string> = {
  auto: 'Find out automatically',
  en: 'English',
  hi: 'Hindi',
  hinglish: 'Hinglish',
}

/** The address of an exported transcript, for downloads and for the player. */
export function exportUrl(projectId: string, format: ExportFormat, version?: number) {
  const query = new URLSearchParams({ format })
  if (version) query.set('version', String(version))
  return `/api/v1/projects/${projectId}/transcript/export?${query}`
}

/** `version` is null for the newest one. */
export function useTranscript(projectId: string, version: number | null, enabled: boolean) {
  return useQuery({
    queryKey: [...transcriptsKey, projectId, version],
    queryFn: ({ signal }) =>
      request<Transcript>(
        `/projects/${projectId}/transcript${version ? `?version=${version}` : ''}`,
        { signal },
      ),
    enabled,
  })
}

/** Make the transcript, or make it again with another language. */
export function useTranscribe(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: TranscriptRequest) =>
      request<ProjectDetail>(`/projects/${projectId}/transcribe`, { method: 'POST', body }),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: projectsKey }),
        client.invalidateQueries({ queryKey: jobsKey }),
      ]),
  })
}

export function useRefreshTranscript(projectId: string) {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: [...transcriptsKey, projectId] })
}

/** Change one sentence. The answer replaces only this sentence on the page. */
export function useUpdateSegment(transcript: Transcript, projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...body }: SegmentUpdate & { id: string }) =>
      request<SegmentChanged>(`/transcript/segments/${id}`, { method: 'PATCH', body }),
    onSuccess: ({ segment, accuracy }) =>
      client.setQueriesData<Transcript>({ queryKey: [...transcriptsKey, projectId] }, (old) =>
        old?.id === transcript.id
          ? {
              ...old,
              accuracy,
              segments: old.segments.map((item) => (item.id === segment.id ? segment : item)),
            }
          : old,
      ),
  })
}

/** Mark sentences as a moment you would publish, or remove the mark. */
export function useStarSentences(transcript: Transcript, projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...body }: Schemas['StarRequest'] & { id: string }) =>
      request<Schemas['StarsChanged']>(`/transcript/segments/${id}/star`, { method: 'POST', body }),
    onSuccess: ({ segment_ids, is_starred }) => {
      const changed = new Set(segment_ids)
      client.setQueriesData<Transcript>({ queryKey: [...transcriptsKey, projectId] }, (old) =>
        old?.id === transcript.id
          ? {
              ...old,
              segments: old.segments.map((item) =>
                changed.has(item.id) ? { ...item, is_starred } : item,
              ),
            }
          : old,
      )
    },
  })
}

export function useRenameSpeaker(projectId: string) {
  const refresh = useRefreshTranscript(projectId)
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) =>
      request<Speaker>(`/speakers/${id}`, { method: 'PATCH', body: { name } }),
    onSuccess: refresh,
  })
}
