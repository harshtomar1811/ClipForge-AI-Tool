import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'
import { captionTemplatesKey, type CaptionTemplate, type Choices } from '@/api/exports'

export type Timeline = Schemas['TimelineRead']
export type TimelineSentence = Schemas['TimelineSentence']
export type TimelineWord = Schemas['TimelineWord']
export type CaptionOptions = Schemas['CaptionOptions']
export type CaptionStyle = Schemas['CaptionStyle']
export type FontInfo = Schemas['FontRead']
export type PartSnapshot = Schemas['PartSnapshot']
export type RecentClip = Schemas['RecentClip']
export type DraftSaved = Schemas['DraftSaved']

const timelinesKey = ['timelines'] as const

/** A name for this open page. So the backend can tell its saves from another tab. */
export const EDITOR_ID = crypto.randomUUID()

/** Words, waves and camera cuts, also a little before and after the clip. */
export function useTimeline(clipId: string, aroundSeconds: number) {
  return useQuery({
    queryKey: [...timelinesKey, clipId, aroundSeconds],
    queryFn: ({ signal }) =>
      request<Timeline>(`/clips/${clipId}/timeline?around_seconds=${aroundSeconds}`, { signal }),
    // The old one stays while more of the video is loaded.
    placeholderData: (old) => old,
    staleTime: Infinity,
  })
}

/** After a correction in the transcript, everything with words is out of date. */
export function useRefreshWords() {
  const client = useQueryClient()
  return () =>
    Promise.all(
      [timelinesKey, ['plan'], ['picture'], ['transcripts']].map((queryKey) =>
        client.invalidateQueries({ queryKey }),
      ),
    )
}

export type Draft = { choices: Choices; revision: number; parts?: PartSnapshot[] }

/** `keepalive` lets the request finish even when the page is closed right now. */
export function saveDraft(clipId: string, draft: Draft) {
  return request<DraftSaved>(`/clips/${clipId}/draft`, {
    method: 'PUT',
    body: { ...draft, editor: EDITOR_ID },
    keepalive: true,
  })
}

export function readVersion(clipId: string, number: number) {
  return request<Schemas['VersionDetail']>(`/clips/${clipId}/versions/${number}`)
}

export function useCaptionOptions() {
  return useQuery({
    queryKey: ['caption-options'],
    queryFn: ({ signal }) => request<CaptionOptions>('/caption-options', { signal }),
    staleTime: Infinity,
  })
}

/** Correct a sentence of the transcript without leaving the editor. */
export function useCorrectSentence() {
  const refresh = useRefreshWords()
  return useMutation({
    mutationFn: ({ id, text }: { id: string; text: string }) =>
      request<Schemas['SegmentChanged']>(`/transcript/segments/${id}`, {
        method: 'PATCH',
        body: { text },
      }),
    onSuccess: refresh,
  })
}

type TemplateAction =
  | { action: 'create'; name: string; style: CaptionStyle }
  | { action: 'change'; id: string; style: CaptionStyle }
  | { action: 'delete'; id: string }

/** Caption styles of your own. Answers with the changed one, or nothing after deleting. */
export function useChangeTemplates() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (change: TemplateAction) => {
      switch (change.action) {
        case 'create':
          return request<CaptionTemplate>('/caption-templates', {
            method: 'POST',
            body: { name: change.name, style: change.style },
          })
        case 'change':
          return request<CaptionTemplate>(`/caption-templates/${change.id}`, {
            method: 'PATCH',
            body: { style: change.style },
          })
        case 'delete':
          return request<null>(`/caption-templates/${change.id}`, { method: 'DELETE' })
      }
    },
    onSuccess: () => client.invalidateQueries({ queryKey: captionTemplatesKey }),
  })
}

/** The clips of all projects that you worked on last. */
export function useRecentClips(limit: number) {
  return useQuery({
    queryKey: ['clips', 'recent', limit],
    queryFn: ({ signal }) => request<RecentClip[]>(`/clips?limit=${limit}`, { signal }),
  })
}
