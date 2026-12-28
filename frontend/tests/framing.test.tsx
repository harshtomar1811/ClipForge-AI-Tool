import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Crop, CropWindow, Part } from '@/api/framing'
import type { Clip } from '@/api/highlights'
import { drawOverlay, drawVertical } from '@/features/framing/drawing'
import { facesAt, partAt, windowAt } from '@/features/framing/geometry'
import { fakeApi, makeJob, makeProject, renderApp } from './helpers'

const project = makeProject({ has_transcript: true })
const clipId = '33333333-3333-4333-8333-333333333333'
const page = `/clips/${project.id}/${clipId}`
const getProject = `GET /projects/${project.id}`
const getClips = `GET /projects/${project.id}/clips`
const getCrop = `GET /clips/${clipId}/crop`

const windowTo = (x: number, y = 0): CropWindow => ({
  width: 0.3164,
  height: 1,
  points: [{ time_ms: 10_000, x, y }],
})

function makePart(id: string, start: number, end: number, changes: Partial<Part> = {}): Part {
  return {
    id,
    start_ms: start,
    end_ms: end,
    layout: 'single',
    people: [0],
    windows: [windowTo(0.1)],
    reason: 'speaker',
    explanation: 'This person speaks',
    confidence: 0.8,
    needs_check: false,
    is_manual: false,
    is_checked: false,
    visible: [0, 1],
    ...changes,
  }
}

function makeCrop(changes: Partial<Crop> = {}): Crop {
  return {
    clip_id: clipId,
    project_id: project.id,
    title: 'The day the oven burned',
    start_ms: 10_000,
    end_ms: 30_000,
    width: 1920,
    height: 1080,
    created_at: '2026-12-28T12:00:00Z',
    people: [
      { number: 0, name: 'Asha', has_voice: true },
      { number: 1, name: 'Person 2', has_voice: false },
    ],
    faces: [
      {
        person: 0,
        start_ms: 10_000,
        step_ms: 120,
        boxes: [
          [0.2, 0.3, 0.1, 0.2],
          [0.3, 0.3, 0.1, 0.2],
        ],
        talking: [0.9, 0.1],
      },
    ],
    shots: [
      { start_ms: 10_000, end_ms: 20_000, is_screen: false },
      { start_ms: 20_000, end_ms: 30_000, is_screen: false },
    ],
    parts: [
      makePart('first', 10_000, 20_000),
      makePart('second', 20_000, 30_000, {
        layout: 'split',
        people: [0, 1],
        windows: [windowTo(0.1), windowTo(0.6)],
        reason: 'unclear',
        explanation: 'It is not clear who speaks',
        needs_check: true,
      }),
    ],
    report: { model: 'LR-ASD', device: 'Graphics card', seconds: 9, gpu_memory_mb: 512, notes: [] },
    check_video_at: null,
    ...changes,
  }
}

const clip: Clip = {
  id: clipId,
  candidate_id: 'candidate',
  title: 'The day the oven burned',
  start_ms: 10_000,
  end_ms: 30_000,
  created_at: '2026-12-28T12:00:00Z',
  is_framed: false,
  parts_to_check: 0,
}

function answers(crop: () => { status?: number; body: unknown }) {
  return {
    'GET /projects': () => ({ body: { items: [project], total: 1 } }),
    [getProject]: () => ({ body: project }),
    [getClips]: () => ({ body: [clip] }),
    [getCrop]: crop,
  }
}

const notFramed = {
  status: 404,
  body: { error: { code: 'not_framed', message: 'None.', details: {}, request_id: null } },
}

describe('the vertical frame', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    )
  })

  it('leads to the part that needs a look, and accepts it', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    const crop = makeCrop()
    fakeApi({
      ...answers(() => ({ body: crop })),
      'POST /crop-parts/second/check': (body) => {
        sent.push(body)
        const [first, second] = crop.parts
        const parts = [first!, { ...second!, needs_check: false, is_checked: true }]
        return { body: { ...crop, parts } }
      },
    })
    renderApp(page)
    expect(await screen.findByRole('heading', { name: 'Part 1 of 2' })).toBeInTheDocument()
    expect(screen.getByText('ClipForge was not sure about one part.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show it' }))
    const part = within(screen.getByRole('region', { name: 'Part 2' }))
    expect(part.getByText('Please check')).toBeInTheDocument()
    expect(part.getByText(/0:10 to 0:20. It is not clear who speaks/)).toBeInTheDocument()
    expect(part.getByRole('button', { name: 'Split screen' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await user.click(part.getByRole('button', { name: 'Looks right' }))
    await waitFor(() =>
      expect(screen.queryByText('ClipForge was not sure about one part.')).not.toBeInTheDocument(),
    )
    expect(sent).toEqual([{ is_checked: true }])
    expect(screen.getByRole('button', { name: 'Back to automatic' })).toBeInTheDocument()
  })

  it('sends your choice of a person, a layout and a place', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    const crop = makeCrop()
    fakeApi({
      ...answers(() => ({ body: crop })),
      [`PUT /clips/${clipId}/crop`]: (body) => {
        sent.push(body)
        const { layout, people } = body as { layout: Part['layout']; people: number[] }
        const windows = layout === 'fit' ? [] : [windowTo(0.4)]
        const parts = [
          makePart('first', 10_000, 20_000, { layout, people, windows, is_manual: true }),
          crop.parts[1]!,
        ]
        return { body: { ...crop, parts } }
      },
    })
    renderApp(page)
    const other = await screen.findByRole('button', { name: 'Person 2' })
    expect(screen.getByRole('button', { name: 'Asha' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(other)
    await waitFor(() => expect(other).toHaveAttribute('aria-pressed', 'true'))
    await user.click(screen.getByRole('button', { name: 'Whole picture' }))
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Whole picture' })).toHaveAttribute(
        'aria-pressed',
        'true',
      ),
    )
    await user.click(screen.getByRole('button', { name: 'Fixed place' }))
    const slider = await screen.findByRole('slider', { name: 'From left to right' })
    expect(slider).toHaveValue('0.4')
    expect(sent).toEqual([
      { part_id: 'first', layout: 'single', people: [1] },
      { part_id: 'first', layout: 'fit', people: [] },
      { part_id: 'first', layout: 'centre', people: [], x: 0.5, y: 0.5 },
    ])
  })

  it('cuts a part where the video stands', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    fakeApi({
      ...answers(() => ({ body: makeCrop() })),
      'POST /crop-parts/second/cut': (body) => {
        sent.push(body)
        return { body: makeCrop() }
      },
    })
    renderApp(page)
    const parts = await screen.findAllByRole('button', { name: /^Part \d/ })
    expect(parts.map((part) => part.getAttribute('aria-label'))).toEqual([
      'Part 1, 0:00 to 0:10: Asha',
      'Part 2, 0:10 to 0:20: Asha and Person 2, please check',
    ])
    await user.click(parts[1]!)
    // Directly at the beginning there is nothing to cut.
    expect(screen.getByRole('button', { name: 'Cut here' })).toBeDisabled()
    const video = screen.getByLabelText<HTMLVideoElement>(/The original picture/)
    video.currentTime = 25
    video.dispatchEvent(new Event('seeked'))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Cut here' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: 'Cut here' }))
    await waitFor(() => expect(sent).toEqual([{ time_ms: 25_000 }]))
  })

  it('frames a clip and shows the result when it is ready', async () => {
    const user = userEvent.setup()
    let state: 'none' | 'working' | 'done' = 'none'
    const job = makeJob({
      stage: 'framing',
      clip_id: clipId,
      status: 'processing',
      progress: 0.6,
      message: 'Finding out who speaks',
    })
    fakeApi({
      ...answers(() => (state === 'done' ? { body: makeCrop() } : notFramed)),
      [getProject]: () => ({
        body: state === 'working' ? { ...project, status: 'processing', jobs: [job] } : project,
      }),
      [`POST /clips/${clipId}/reframe`]: () => {
        state = 'working'
        return { status: 202, body: project }
      },
    })
    renderApp(page)
    await user.click(await screen.findByRole('button', { name: 'Frame this clip' }))
    expect(await screen.findByText('Finding out who speaks')).toBeInTheDocument()
    state = 'done'
    expect(
      await screen.findByRole('heading', { name: 'Part 1 of 2' }, { timeout: 4000 }),
    ).toBeInTheDocument()
    expect(screen.getByText(/Graphics card, took 0:09, 0.5 GB/)).toBeInTheDocument()
  })

  it('shows on the list of clips what is ready and what needs a look', async () => {
    const user = userEvent.setup()
    const calls = fakeApi({
      ...answers(() => notFramed),
      [getClips]: () => ({
        body: [
          clip,
          { ...clip, id: 'b', title: 'Second' },
          { ...clip, id: 'c', title: 'Third', is_framed: true, parts_to_check: 2 },
        ],
      }),
      [`GET /projects/${project.id}/candidates`]: () => ({ status: 200, body: highlights }),
      'GET /highlights/options': () => ({ body: { criteria: [], model_is_ready: true } }),
      [`POST /projects/${project.id}/reframe`]: () => ({ status: 202, body: project }),
    })
    renderApp(`/clips/${project.id}?view=accepted`)
    expect(await screen.findByText('2 to check')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Vertical frame of Third' })).toHaveAttribute(
      'href',
      `/clips/${project.id}/c`,
    )
    await user.click(screen.getByRole('button', { name: 'Frame all 2 clips' }))
    await waitFor(() => expect(calls).toContain(`POST /projects/${project.id}/reframe`))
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

describe('the geometry of windows', () => {
  const moving: CropWindow = {
    width: 0.3,
    height: 1,
    points: [
      { time_ms: 1_000, x: 0, y: 0.2 },
      { time_ms: 2_000, x: 0.4, y: 0 },
    ],
  }

  it('moves in straight lines and waits at the ends', () => {
    expect(windowAt(moving, 0)).toMatchObject({ x: 0, y: 0.2 })
    expect(windowAt(moving, 1_250).x).toBeCloseTo(0.1)
    expect(windowAt(moving, 1_250).y).toBeCloseTo(0.15)
    expect(windowAt(moving, 5_000)).toMatchObject({ x: 0.4, y: 0 })
  })

  it('gives a picture beside a cut to the right part', () => {
    const { parts } = makeCrop()
    expect(partAt(parts, 19_999.2)?.id).toBe('second')
    expect(partAt(parts, 19_966)?.id).toBe('first')
    expect(partAt(parts, 40_000)?.id).toBe('second')
  })

  it('finds faces between two known places', () => {
    const [face] = facesAt(makeCrop(), 10_060)
    expect(face!.box[0]).toBeCloseTo(0.25)
    expect(facesAt(makeCrop(), 9_000)).toEqual([])
    expect(facesAt(makeCrop(), 12_000)).toEqual([])
  })

  it('forgets a face at a camera cut', () => {
    const [track] = makeCrop().faces
    const crop = makeCrop({ faces: [{ ...track!, start_ms: 19_880 }] })
    expect(facesAt(crop, 19_990)).toHaveLength(1)
    expect(facesAt(crop, 20_000)).toEqual([])
  })
})

describe('the vertical picture', () => {
  const video = { videoWidth: 1280, videoHeight: 720 } as HTMLVideoElement
  function makePainter() {
    const drawImage = vi.fn()
    const strokeRect = vi.fn()
    const painter = new Proxy(
      { drawImage, strokeRect, measureText: () => ({ width: 40 }) } as Record<string, unknown>,
      { get: (target, name) => target[name as string] ?? vi.fn(), set: () => true },
    ) as unknown as CanvasRenderingContext2D
    return { painter, drawImage, strokeRect }
  }

  it('cuts one window out of the picture', () => {
    const { painter, drawImage } = makePainter()
    const part = makePart('a', 0, 1_000, { windows: [windowTo(0.5)] })
    drawVertical(painter, { width: 270, height: 480 }, video, part, 0)
    expect(drawImage).toHaveBeenCalledOnce()
    const [, x, y, w, h, left, top, width, height] = drawImage.mock.calls[0]!
    expect([x, y, h]).toEqual([640, 0, 720])
    expect(w).toBeCloseTo(405, 0)
    expect([left, top, width, height]).toEqual([0, 0, 270, 480])
  })

  it('puts two windows above each other, and a whole picture over a blurred one', () => {
    const { painter, drawImage } = makePainter()
    const size = { width: 270, height: 480 }
    drawVertical(painter, size, video, makeCrop().parts[1], 0)
    expect(drawImage.mock.calls.map((call) => call[6])).toEqual([0, 240])
    drawImage.mockClear()
    drawVertical(painter, size, video, makePart('a', 0, 1, { layout: 'fit', windows: [] }), 0)
    const [, x, y, w, h] = drawImage.mock.calls[1]!
    expect([x, w]).toEqual([0, 270])
    expect(y + h / 2).toBeCloseTo(240)
  })

  it('draws a box around every face and every window', () => {
    const { painter, strokeRect } = makePainter()
    const crop = makeCrop()
    drawOverlay(painter, { width: 1000, height: 500 }, crop, crop.parts[1], 10_000, 1)
    expect(strokeRect).toHaveBeenCalledTimes(3)
    expect(strokeRect.mock.calls[2]).toEqual([200, 150, 100, 100])
  })
})
