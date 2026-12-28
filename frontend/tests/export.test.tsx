import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ClipEdit, Plan, Render } from '@/api/exports'
import type { Clip } from '@/api/highlights'
import { fakeApi, makeProject, renderApp } from './helpers'

const project = makeProject({ has_transcript: true })
const clipId = '33333333-3333-4333-8333-333333333333'
const page = `/clips/${project.id}/${clipId}/export`

const plan: Plan = {
  length_ms: 46_000,
  original_ms: 49_000,
  caption_lines: 12,
  zooms: 0,
  cuts: [
    makeCut('silence:12000', 'silence', '', { is_on: true }),
    makeCut('sound:15000', 'sound', 'um', { is_rough: true }),
    makeCut('word:20000', 'word', 'basically'),
  ],
}

function makeCut(
  key: string,
  kind: Plan['cuts'][number]['kind'],
  text: string,
  changes: Partial<Plan['cuts'][number]> = {},
) {
  const start = Number(key.split(':')[1])
  return {
    key,
    kind,
    text,
    start_ms: start,
    end_ms: start + 1_500,
    is_on: false,
    is_rough: false,
    ...changes,
  }
}

function makeRender(changes: Partial<Render> = {}): Render {
  return {
    id: 'render',
    clip_id: clipId,
    project_id: project.id,
    title: 'The oven',
    version: 1,
    width: 1080,
    height: 1920,
    frame_rate: 25,
    quality: 'fast',
    status: 'completed',
    progress: 1,
    message: 'Finished',
    error_message: null,
    job_id: 'job',
    size_bytes: 40 * 1024 * 1024,
    duration_ms: 46_000,
    report: {
      pictures: 1150,
      encoder: 'h264_nvenc',
      seconds: 21,
      loudness_before: -20,
      loudness_after: -14,
      notes: [],
    },
    created_at: '2026-12-28T12:00:00Z',
    finished_at: '2026-12-28T12:01:00Z',
    ...changes,
  }
}

function makeEdit(changes: Partial<ClipEdit> = {}): ClipEdit {
  return {
    id: clipId,
    project_id: project.id,
    title: 'The oven',
    start_ms: 10_000,
    end_ms: 59_000,
    is_framed: true,
    choices: {
      captions: 'bold',
      headline: 'The oven',
      headline_seconds: 3,
      shorten_silences: true,
      longest_gap_ms: 700,
      kept_gap_ms: 250,
      remove_fillers: true,
      switched: [],
      zooms: false,
      even_loudness: true,
    },
    plan,
    versions: [],
    sizes: [
      { height: 1920, width: 1080, enlarged: 1.78 },
      { height: 3840, width: 2160, enlarged: 3.56 },
    ],
    frame_rate: 25,
    renders: [],
    ...changes,
  }
}

const style = { font: 'poppins' }
const templates = [
  { id: 'bold', name: 'Bold', is_built_in: true, style },
  { id: 'calm', name: 'Calm', is_built_in: true, style },
]

function answers(edit: () => ClipEdit, sent: Record<string, unknown[]> = {}) {
  const keep = (name: string) => (body: unknown) => {
    ;(sent[name] ??= []).push(body)
  }
  return {
    'GET /projects': () => ({ body: { items: [project], total: 1 } }),
    [`GET /projects/${project.id}`]: () => ({ body: project }),
    [`GET /clips/${clipId}`]: () => ({ body: edit() }),
    'GET /caption-templates': () => ({ body: templates }),
    [`POST /clips/${clipId}/plan`]: (body: unknown) => {
      keep('plan')(body)
      return { body: plan }
    },
    [`POST /clips/${clipId}/preview-frame`]: (body: unknown) => {
      keep('picture')(body)
      return { body: 'a picture' }
    },
  }
}

describe('finishing a clip', () => {
  beforeEach(() => vi.stubGlobal('scrollTo', vi.fn()))

  it('sends every choice with the export', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    fakeApi({
      ...answers(() => makeEdit()),
      [`POST /clips/${clipId}/render`]: (body) => {
        sent.push(body)
        return { status: 202, body: makeRender({ status: 'pending' }) }
      },
    })
    renderApp(page)
    await user.click(await screen.findByRole('radio', { name: 'Calm' }))
    const headline = screen.getByRole('textbox', { name: 'Text of the headline' })
    await user.clear(headline)
    await user.type(headline, 'माँ की किताब')
    await user.click(screen.getByRole('radio', { name: 'Whole clip' }))
    await user.click(screen.getByRole('checkbox', { name: /Shorten long pauses/ }))
    await user.click(screen.getByText('Decide piece by piece: 1 of 3 cut out'))
    await user.click(screen.getByRole('checkbox', { name: /“basically”, 1.5 s/ }))
    await user.click(screen.getByRole('radio', { name: '4K' }))
    expect(screen.getByText(/enlarged 3.6 times. The file gets much larger/)).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Best' }))
    await user.click(screen.getByRole('button', { name: 'Export' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toEqual({
      height: 3840,
      quality: 'best',
      frame_rate: 'source',
      choices: {
        ...makeEdit().choices,
        captions: 'calm',
        headline: 'माँ की किताब',
        headline_seconds: 0,
        shorten_silences: false,
        switched: ['word:20000'],
      },
    })
  })

  it('explains the cuts and shows the time they save', async () => {
    fakeApi(answers(() => makeEdit()))
    renderApp(page)
    const speech = within(await screen.findByRole('region', { name: 'Speech' }))
    expect(speech.getByText('3.0 seconds shorter')).toBeInTheDocument()
    expect(speech.getByRole('checkbox', { name: /0:02.*Pause, 1.5 s/ })).toBeChecked()
    expect(speech.getByRole('checkbox', { name: /“um”.*you may hear the cut/ })).not.toBeChecked()
  })

  it('draws the picture again after a change, but not for every letter', async () => {
    const user = userEvent.setup()
    const sent: Record<string, { choices: ClipEdit['choices']; time_ms: number }[]> = {}
    fakeApi(answers(() => makeEdit(), sent))
    renderApp(page)
    const picture = await screen.findByRole('img', { name: 'The finished clip at 0:01' })
    expect(picture.getAttribute('src')).toMatch(/^data:/)
    const before = sent.picture!.length
    await user.type(screen.getByRole('textbox', { name: 'Text of the headline' }), ' burned down')
    await waitFor(() => expect(sent.picture!.at(-1)!.choices.headline).toBe('The oven burned down'))
    expect(sent.picture!.length - before).toBeLessThan(5)
  })

  it('shows an export while it is made, and then offers the file', async () => {
    const user = userEvent.setup()
    let renders = [makeRender({ status: 'processing', progress: 0.4, message: 'Making the video' })]
    const calls = fakeApi({
      ...answers(() => makeEdit({ renders })),
      'DELETE /renders/render': () => {
        renders = []
        return { status: 204, body: null }
      },
    })
    renderApp(page)
    expect(await screen.findByText('Full HD: Making the video')).toBeInTheDocument()
    renders = [makeRender()]
    const download = await screen.findByRole('link', { name: 'Download' }, { timeout: 4000 })
    expect(download).toHaveAttribute('href', '/api/v1/renders/render/file?download=true')
    expect(screen.getByText(/Full HD, 0:46, 40 MB/)).toBeInTheDocument()
    expect(screen.getByText(/Took 0:21 on the graphics card/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Play' }))
    expect(screen.getByLabelText('The finished clip The oven')).toHaveAttribute(
      'src',
      '/api/v1/renders/render/file',
    )
    await user.click(screen.getByRole('button', { name: 'Delete this export' }))
    await user.click(screen.getByRole('button', { name: 'Delete export' }))
    await waitFor(() => expect(calls).toContain('DELETE /renders/render'))
    await waitFor(() => expect(screen.queryByText('Your exports')).not.toBeInTheDocument())
  })

  it('says why an export failed', async () => {
    const failed = makeRender({ status: 'failed', error_message: 'The disk is full.' })
    fakeApi(answers(() => makeEdit({ renders: [failed] })))
    renderApp(page)
    expect(await screen.findByText('The disk is full.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Download' })).not.toBeInTheDocument()
  })

  it('needs a vertical frame first', async () => {
    fakeApi(answers(() => makeEdit({ is_framed: false, plan: null })))
    renderApp(page)
    expect(await screen.findByText('No vertical frame yet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Frame this clip' })).toHaveAttribute(
      'href',
      `/clips/${project.id}/${clipId}`,
    )
  })
})

describe('the accepted clips', () => {
  const clip: Clip = {
    id: clipId,
    candidate_id: 'candidate',
    title: 'First',
    start_ms: 10_000,
    end_ms: 30_000,
    created_at: '2026-12-28T12:00:00Z',
    is_framed: true,
    parts_to_check: 0,
  }

  it('exports all framed clips that have no file yet', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    const clips = ['b', 'c'].map((id) => ({ ...clip, id, title: `Clip ${id}` }))
    fakeApi({
      ...answers(() => makeEdit()),
      [`GET /projects/${project.id}/clips`]: () => ({ body: [clip, ...clips] }),
      [`GET /projects/${project.id}/renders`]: () => ({ body: [makeRender()] }),
      [`GET /projects/${project.id}/candidates`]: () => ({ body: highlights }),
      'GET /highlights/options': () => ({ body: { criteria: [], model_is_ready: true } }),
      'POST /renders/batch': (body) => {
        sent.push(body)
        const problems = [{ clip_id: 'c', message: 'The original video is missing.' }]
        return { status: 202, body: { renders: [], problems } }
      },
    })
    renderApp(`/clips/${project.id}?view=accepted`)
    await waitFor(() =>
      expect(screen.getByRole('link', { name: 'Export First' })).toHaveTextContent('Exported'),
    )
    await user.click(screen.getByRole('button', { name: 'Export all 2 framed clips' }))
    expect(await screen.findByText('The original video is missing.')).toBeInTheDocument()
    expect(sent).toEqual([{ clip_ids: ['b', 'c'] }])
  })
})

const highlights = {
  run: {
    id: 'run',
    created_at: '2026-12-27T12:00:00Z',
    min_ms: 15_000,
    max_ms: 90_000,
    wanted: 10,
    topic: '',
    weights: {},
    measured_only: false,
    summary: '',
    possible: 10,
    compared: 5,
    report: { model: 'qwen', device: 'Graphics card', seconds: 8, notes: [] },
    transcript_version: 1,
    is_outdated: false,
  },
  runs: [],
  candidates: [],
}
