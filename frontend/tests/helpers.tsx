import { QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'

import type { Clip } from '@/api/highlights'
import type { Job } from '@/api/jobs'
import type { ProjectDetail, SourceOptions } from '@/api/projects'
import type { SystemReport } from '@/api/system'
import { createQueryClient } from '@/app/queryClient'
import { routes } from '@/app/router'

/** Shows the real application at an address. Only the network is replaced. */
export function renderApp(path: string) {
  const client = createQueryClient()
  client.setDefaultOptions({ queries: { networkMode: 'always', retry: false } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

type Answer = { status?: number; body: unknown }

/** Answers requests from a list such as `{ 'GET /system': () => ({ body: report }) }`. */
export function fakeApi(handlers: Record<string, (body: unknown) => Answer>) {
  const calls: string[] = []
  vi.stubGlobal('fetch', async (address: string, options: RequestInit = {}) => {
    const path = address.replace('/api/v1', '').split('?')[0]
    const name = `${options.method ?? 'GET'} ${path}`
    calls.push(name)
    const handler = handlers[name]
    if (!handler) throw new TypeError(`No answer prepared for ${name}`)
    const { status = 200, body } = handler(options.body ? JSON.parse(String(options.body)) : null)
    return new Response(JSON.stringify(body), { status })
  })
  return calls
}

export function makeJob(changes: Partial<Job> = {}): Job {
  return {
    id: '11111111-1111-4111-8111-111111111111',
    stage: 'self_test',
    label: 'Self-test',
    project_id: null,
    project_title: null,
    clip_id: null,
    queue: 'cpu',
    status: 'pending',
    progress: 0,
    message: 'Waiting for a worker',
    attempt: 0,
    max_attempts: 3,
    cancel_requested: false,
    result: null,
    error_code: null,
    error_message: null,
    created_at: '2026-12-23T12:00:00Z',
    started_at: null,
    finished_at: null,
    ...changes,
  }
}

export const sourceOptions: SourceOptions = {
  max_upload_bytes: 10 * 1024 ** 3,
  available_bytes: 400 * 1024 ** 3,
  extensions: ['.mp4', '.mov', '.mkv'],
  youtube_links_enabled: true,
  speech: {
    languages: ['en', 'hi', 'hinglish'],
    can_detect_language: true,
    can_separate_speakers: true,
  },
}

export function makeProject(changes: Partial<ProjectDetail> = {}): ProjectDetail {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    title: 'Interview',
    status: 'ready',
    progress: 1,
    source_type: 'upload',
    source_name: 'Interview.mp4',
    created_at: '2026-12-26T12:00:00Z',
    duration_ms: 95_000,
    width: 1920,
    height: 1080,
    size_bytes: 50 * 1024 ** 2,
    thumbnail_id: 'picture',
    preview_id: 'preview',
    error_message: null,
    language: 'auto',
    speaker_count: null,
    has_transcript: false,
    clips: 0,
    steps: [
      { stage: 'audio', label: 'Extract the sound', status: 'completed', progress: 1 },
      { stage: 'preview', label: 'Make the preview', status: 'completed', progress: 1 },
    ],
    assets: [
      {
        id: 'source',
        kind: 'source',
        size_bytes: 40 * 1024 ** 2,
        duration_ms: 95_000,
        width: 1920,
        height: 1080,
        frame_rate: 29.97,
        details: { video_codec: 'h264', audio_codec: 'aac', variable_frame_rate: false },
      },
    ],
    jobs: [],
    ...changes,
  }
}

export function makeClip(changes: Partial<Clip> = {}): Clip {
  return {
    id: '33333333-3333-4333-8333-333333333333',
    candidate_id: 'candidate',
    title: 'The day the oven burned',
    start_ms: 10_000,
    end_ms: 30_000,
    created_at: '2026-12-28T12:00:00Z',
    changed_at: '2026-12-28T12:00:00Z',
    is_edited: false,
    picture: '/api/v1/clips/33333333-3333-4333-8333-333333333333/picture?key=1',
    is_framed: false,
    parts_to_check: 0,
    ...changes,
  }
}

export const healthyReport: SystemReport = {
  status: 'ok',
  version: '0.1.0',
  checked_at: '2026-12-23T12:00:00Z',
  checks: [
    {
      id: 'gpu',
      title: 'Graphics card',
      status: 'ok',
      summary: 'NVIDIA GeForce RTX 4050 Laptop GPU',
      fix: '',
      facts: [{ label: 'GPU memory', value: '6.0 GB' }],
    },
    {
      id: 'queue',
      title: 'Job queue',
      status: 'ok',
      summary: 'Redis and both workers are ready',
      fix: '',
      facts: [],
    },
  ],
}
