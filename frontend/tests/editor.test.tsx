import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent, { type UserEvent } from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { Timeline } from '@/api/editor'
import type { ClipEdit, Plan, Render } from '@/api/exports'
import { fakeApi, makeClip, makeProject, renderApp } from './helpers'

const project = makeProject({ has_transcript: true })
const clipId = '33333333-3333-4333-8333-333333333333'
const page = `/clips/${project.id}/${clipId}/edit`

const plan: Plan = {
  start_ms: 10_000,
  end_ms: 59_000,
  length_ms: 46_000,
  original_ms: 49_000,
  pieces: [
    { start_ms: 10_000, end_ms: 12_000, at_ms: 0 },
    { start_ms: 13_500, end_ms: 59_000, at_ms: 2_000 },
  ],
  parts: [],
  zooms: [],
  style: null,
  captions: [],
  headline: null,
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
    framed_start_ms: 10_000,
    framed_end_ms: 59_000,
    video_ms: 600_000,
    width: 1920,
    height: 1080,
    preview_id: 'preview',
    headlines: ['The oven', 'It burned at night'],
    revision: 3,
    saved_at: null,
    choices: {
      start_ms: 10_000,
      end_ms: 59_000,
      removed: [],
      look: null,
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

const style = {
  font: 'poppins',
  size: 0.046,
  uppercase: true,
  colour: '#FFFFFF',
  highlight: 'colour',
  highlight_colour: '#FFE14D',
  strong_colour: null,
  outline_colour: '#000000',
  outline: 0.004,
  shadow: 0,
  plate: 0,
  plate_colour: '#000000',
  most_words: 3,
  position: 0.72,
  punctuation: false,
  animated: true,
}
const templates = [
  { id: 'bold', name: 'Bold', is_built_in: true, style },
  { id: 'calm', name: 'Calm', is_built_in: true, style },
]
const options = {
  fonts: [{ name: 'poppins', label: 'Poppins', address: '/font', ascent: 1.1, descent: 0.4 }],
  colours: [
    { name: 'White', value: '#FFFFFF' },
    { name: 'Yellow', value: '#FFE14D' },
  ],
  size: { smallest: 0.02, largest: 0.09 },
  position: { smallest: 0.15, largest: 0.95 },
  outline: { smallest: 0, largest: 0.01 },
  most_words: { smallest: 1, largest: 7 },
}
const said = ['It', 'burned', 'um,', 'basically', 'down.']
const timeline: Timeline = {
  start_ms: 0,
  end_ms: 74_000,
  video_ms: 600_000,
  step_ms: 20,
  peaks: [],
  camera_cuts: [],
  sentences: [
    {
      id: 'sentence',
      speaker: 'Speaker A',
      text: said.join(' '),
      words: said.map((text, index) => ({
        text,
        start_ms: 16_000 + index * 1_000,
        end_ms: 16_800 + index * 1_000,
        filler: null,
      })),
    },
  ],
}

function answers(edit: () => ClipEdit, sent: Record<string, unknown[]> = {}) {
  const keep = (name: string) => (body: unknown) => {
    ;(sent[name] ??= []).push(body)
  }
  let revision = edit().revision
  return {
    'GET /projects': () => ({ body: { items: [project], total: 1 } }),
    [`GET /projects/${project.id}`]: () => ({ body: project }),
    [`GET /projects/${project.id}/clips`]: () => ({ body: [makeClip({ is_framed: true })] }),
    [`GET /clips/${clipId}`]: () => ({ body: edit() }),
    [`GET /clips/${clipId}/timeline`]: () => ({ body: timeline }),
    [`GET /clips/${clipId}/crop`]: () => ({
      status: 404,
      body: { error: { code: 'not_framed', message: 'None.', details: {}, request_id: null } },
    }),
    'GET /caption-templates': () => ({ body: templates }),
    'GET /caption-options': () => ({ body: options }),
    [`PUT /clips/${clipId}/draft`]: (body: unknown) => {
      keep('draft')(body)
      revision += 1
      return { body: { revision, saved_at: '2026-12-29T12:00:00Z' } }
    },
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

const openTab = async (user: UserEvent, name: string) =>
  user.click(await screen.findByRole('tab', { name }))

describe('the editor', () => {
  it('sends every choice with the export, after saving it', async () => {
    const user = userEvent.setup()
    const sent: Record<string, unknown[]> = {}
    const exported: unknown[] = []
    const calls = fakeApi({
      ...answers(() => makeEdit(), sent),
      [`POST /clips/${clipId}/render`]: (body) => {
        exported.push(body)
        return { status: 202, body: makeRender({ status: 'pending' }) }
      },
    })
    renderApp(page)
    await openTab(user, 'Style')
    await user.click(await screen.findByRole('button', { name: 'Calm' }))
    await openTab(user, 'Captions')
    const headline = screen.getByRole('textbox', { name: 'Headline' })
    await user.clear(headline)
    await user.type(headline, 'माँ की किताब')
    await user.click(screen.getByRole('radio', { name: 'Whole clip' }))
    await openTab(user, 'Cuts')
    await user.click(screen.getByRole('checkbox', { name: /Shorten long pauses/ }))
    await user.click(screen.getByRole('checkbox', { name: /“basically”, 1.5 s/ }))
    await openTab(user, 'Export')
    await user.click(screen.getByRole('radio', { name: '4K' }))
    expect(screen.getByText(/enlarged 3.6 times. The file gets much larger/)).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Best' }))
    await user.click(screen.getByRole('button', { name: 'Export' }))
    await waitFor(() => expect(exported).toHaveLength(1))
    const choices = {
      ...makeEdit().choices,
      captions: 'calm',
      headline: 'माँ की किताब',
      headline_seconds: 0,
      shorten_silences: false,
      switched: ['word:20000'],
    }
    expect(exported[0]).toEqual({ height: 3840, quality: 'best', frame_rate: 'source', choices })
    expect(sent.draft!.at(-1)).toMatchObject({ choices })
    // Not one request for each letter.
    expect(sent.draft!.length).toBeLessThan(8)
    expect(calls.lastIndexOf(`PUT /clips/${clipId}/draft`)).toBeLessThan(
      calls.indexOf(`POST /clips/${clipId}/render`),
    )
  })

  it('explains the cuts and shows the time they save', async () => {
    const user = userEvent.setup()
    fakeApi(answers(() => makeEdit()))
    renderApp(page)
    await openTab(user, 'Cuts')
    expect(screen.getByText('3.0 seconds shorter')).toBeInTheDocument()
    expect(screen.getByText('Piece by piece: 1 of 3 cut out')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Pause, 1.5 s/ })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: /“um”.*you may hear the cut/ })).not.toBeChecked()
    expect(screen.getByRole('button', { name: 'Show the cut at 0:02' })).toBeInTheDocument()
  })

  it('cuts words out with the keyboard, and undoes it', async () => {
    const user = userEvent.setup()
    const sent: Record<string, { choices: ClipEdit['choices'] }[]> = {}
    fakeApi(answers(() => makeEdit(), sent))
    renderApp(page)
    const word = await screen.findByRole('option', { name: 'burned' })
    act(() => word.focus())
    await user.keyboard('{ArrowRight}{Shift>}{ArrowRight}{/Shift}')
    expect(screen.getByRole('option', { name: 'basically' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    await user.keyboard('{Delete}')
    await waitFor(() =>
      expect(sent.draft!.at(-1)!.choices.removed).toEqual([{ start_ms: 18_000, end_ms: 19_800 }]),
    )
    await user.keyboard('{Control>}z{/Control}')
    await waitFor(() => expect(sent.draft!.at(-1)!.choices.removed).toEqual([]))
    expect(screen.getByRole('button', { name: 'Undo' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Redo' })).toBeEnabled()
  })

  it('never lets the last word go', async () => {
    const user = userEvent.setup()
    fakeApi(answers(() => makeEdit()))
    renderApp(page)
    const word = await screen.findByRole('option', { name: 'It' })
    act(() => word.focus())
    await user.keyboard('{Shift>}{End}{/Shift}{Delete}')
    expect(await screen.findByRole('alert')).toHaveTextContent('At least one word must stay')
  })

  it('asks which changes to keep when another tab has saved', async () => {
    const user = userEvent.setup()
    const saved: { revision: number }[] = []
    fakeApi({
      ...answers(() => makeEdit()),
      [`PUT /clips/${clipId}/draft`]: (body) => {
        saved.push(body as { revision: number })
        if (saved.length === 1) {
          const error = { code: 'edit_conflict', message: 'No.', details: { revision: 8 } }
          return { status: 409, body: { error: { ...error, request_id: null } } }
        }
        return { body: { revision: 9, saved_at: '2026-12-29T12:00:00Z' } }
      },
    })
    renderApp(page)
    await openTab(user, 'Captions')
    await user.type(screen.getByRole('textbox', { name: 'Headline' }), '!')
    await user.click(await screen.findByRole('button', { name: 'From here' }))
    await waitFor(() => expect(saved.map((draft) => draft.revision)).toEqual([3, 8]))
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument())
  })

  it('draws an exact picture on demand, but not for every letter', async () => {
    const user = userEvent.setup()
    const sent: Record<string, { choices: ClipEdit['choices']; time_ms: number }[]> = {}
    fakeApi(answers(() => makeEdit(), sent))
    renderApp(page)
    const headline = await screen.findByRole('textbox', { name: 'Headline' })
    expect(sent.picture).toBeUndefined()
    await user.click(screen.getByRole('button', { name: 'Exact picture' }))
    const picture = await screen.findByRole('img', { name: /The finished clip at/ })
    expect(picture.getAttribute('src')).toMatch(/^data:/)
    const before = sent.picture!.length
    await user.type(headline, ' burned down')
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
    renderApp(`${page}?tab=export`)
    expect(await screen.findByText('Full HD: Making the video')).toBeInTheDocument()
    renders = [makeRender()]
    const download = await screen.findByRole('link', { name: 'Download' }, { timeout: 4000 })
    expect(download).toHaveAttribute('href', '/api/v1/renders/render/file?download=true')
    expect(screen.getByText(/Full HD, 0:46, 40 MB/)).toBeInTheDocument()
    expect(screen.getByText(/Took 0:21 on the graphics card/)).toBeInTheDocument()
    const exports = within(screen.getByRole('region', { name: 'Your exports' }))
    await user.click(exports.getByRole('button', { name: 'Play' }))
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
    // The address of the export page from before the editor.
    renderApp(`/clips/${project.id}/${clipId}/export`)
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
  const clip = makeClip({ title: 'First', is_framed: true })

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
    expect(await screen.findByRole('link', { name: 'Download First' })).toBeInTheDocument()
    expect(screen.getByText('Exported')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Export all 2 framed clips' }))
    expect(await screen.findByText('The original video is missing.')).toBeInTheDocument()
    expect(sent).toEqual([{ clip_ids: ['b', 'c'] }])
    // Or only the ones that you choose, also again.
    await user.click(screen.getByRole('checkbox', { name: 'Choose First' }))
    await user.click(screen.getByRole('button', { name: 'Export 1 chosen' }))
    await waitFor(() => expect(sent.at(-1)).toEqual({ clip_ids: [clip.id] }))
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
