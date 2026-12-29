import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Candidate, Clip, HighlightOptions, Highlights } from '@/api/highlights'
import { countMoments } from '@/features/transcript/TranscriptSidebar'
import { fakeApi, makeClip, makeJob, makeProject, renderApp } from './helpers'

const project = makeProject({ has_transcript: true })
const address = `/projects/${project.id}`
const page = `/clips/${project.id}`

const options: HighlightOptions = {
  model: 'qwen3.5:4b',
  model_is_ready: true,
  problem: '',
  fix: '',
  can_compare_meaning: true,
  criteria: [
    { id: 'hook', label: 'Hook', question: 'Would someone stay?', weight: 0.22 },
    { id: 'ending', label: 'Ending', question: 'Does it finish cleanly?', weight: 0.1 },
    { id: 'relevance', label: 'Topic', question: 'Does it fit?', weight: 0.05 },
  ],
}

function makeCandidate(
  id: string,
  rank: number,
  headline: string,
  changes: Partial<Candidate> = {},
) {
  return {
    id,
    rank,
    start_ms: rank * 30_000,
    end_ms: rank * 30_000 + 25_000,
    total: 90 - rank,
    is_judged: true,
    text: 'I lost everything that day.',
    reason: `Reason ${rank}`,
    scores: [
      {
        criterion: 'hook',
        score: 0.75,
        rating: { rating: 4, quote: 'I lost everything' },
      },
      { criterion: 'ending', score: 0.4, rating: null },
      { criterion: 'relevance', score: null, rating: null },
    ],
    headlines: [
      { text: headline, source: 'model' },
      { text: `Said ${rank}`, source: 'speaker' },
    ],
    status: 'suggested',
    ...changes,
  } satisfies Candidate as Candidate
}

function makeHighlights(changes: Partial<Highlights['run']> = {}): Highlights {
  return {
    run: {
      id: 'run',
      created_at: '2026-12-27T12:00:00Z',
      min_ms: 15_000,
      max_ms: 90_000,
      wanted: 10,
      topic: '',
      weights: {
        hook: 0.22,
        completeness: 0.18,
        information: 0.15,
        standalone: 0.15,
        emotion: 0.1,
        ending: 0.1,
        clarity: 0.05,
        relevance: 0.05,
      },
      measured_only: false,
      summary: 'A baker talks.',
      possible: 1141,
      compared: 20,
      report: { model: 'qwen3.5:4b', device: 'Graphics card', seconds: 80, notes: [] },
      transcript_version: 1,
      is_outdated: false,
      ...changes,
    },
    runs: [{ id: 'run', created_at: '2026-12-27T12:00:00Z' }],
    candidates: [
      makeCandidate('a', 1, 'The day the oven burned'),
      makeCandidate('b', 2, 'Why bakeries fail'),
    ],
  }
}

function answers(highlights: Highlights, clips: Clip[] = []) {
  return {
    'GET /projects': () => ({ body: { items: [project], total: 1 } }),
    [`GET ${address}`]: () => ({ body: project }),
    [`GET ${address}/candidates`]: () => ({ body: highlights }),
    [`GET ${address}/clips`]: () => ({ body: clips }),
    'GET /highlights/options': () => ({ body: options }),
  }
}

describe('the generated clips', () => {
  const play = vi.fn(() => Promise.resolve())
  beforeEach(() => {
    play.mockClear()
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(play)
  })

  it('opens the newest project with a transcript, and explains each score', async () => {
    const user = userEvent.setup()
    fakeApi(answers(makeHighlights()))
    const router = renderApp('/clips')
    const card = within(await screen.findByRole('article', { name: 'The day the oven burned' }))
    expect(router.state.location.pathname).toBe(page)
    expect(screen.getByText(/It does not predict views/)).toBeInTheDocument()
    expect(card.getByText('Reason 1')).toBeInTheDocument()
    await user.click(card.getByText('Why this score?'))
    expect(await card.findByText('75')).toBeInTheDocument()
    expect(card.getByText(/The model gave 4 of 5 for/)).toBeInTheDocument()
    expect(card.getByText('I lost everything')).toBeInTheDocument()
    // Nobody asked for a topic, so that question is not shown.
    expect(card.queryByText('Topic')).not.toBeInTheDocument()
  })

  it('plays a clip from its beginning', async () => {
    fakeApi(answers(makeHighlights()))
    renderApp(page)
    const card = within(await screen.findByRole('article', { name: 'Why bakeries fail' }))
    await userEvent.click(card.getByRole('button', { name: 'Play' }))
    expect(screen.getByLabelText<HTMLVideoElement>('Preview of Interview').currentTime).toBe(60)
    expect(play).toHaveBeenCalledOnce()
    expect(card.getByRole('button', { name: 'Stop' })).toBeInTheDocument()
  })

  it('accepts a clip with the headline you choose', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    const highlights = makeHighlights()
    const clips: Clip[] = []
    fakeApi({
      ...answers(highlights, clips),
      'POST /candidates/a/accept': (body) => {
        sent.push(body)
        clips.push(
          makeClip({ candidate_id: 'a', title: 'Said 1', start_ms: 30_000, end_ms: 55_000 }),
        )
        return { body: { ...highlights.candidates[0], status: 'accepted' } }
      },
      'POST /candidates/a/restore': () => {
        clips.pop()
        return { body: highlights.candidates[0] }
      },
    })
    renderApp(page)
    const card = within(await screen.findByRole('article', { name: 'The day the oven burned' }))
    await user.click(card.getByText('Choose another headline'))
    await user.click(card.getByRole('radio', { name: /Said 1/ }))
    await user.click(card.getByRole('button', { name: 'Accept' }))
    await user.click(await screen.findByRole('radio', { name: 'Accepted 1' }))
    expect(sent).toEqual([{ title: 'Said 1' }])
    expect(screen.getByText('Said 1')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'More for Said 1' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Remove' }))
    await user.click(await screen.findByRole('radio', { name: 'Suggested 2' }))
    expect(screen.getByRole('article', { name: 'The day the oven burned' })).toBeInTheDocument()
  })

  it('keeps the filters in the address', async () => {
    const user = userEvent.setup()
    fakeApi(answers(makeHighlights()))
    const router = renderApp(page)
    await screen.findByRole('article', { name: 'The day the oven burned' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Length' }), 'Over 60 s')
    expect(await screen.findByText('No clip fits these filters.')).toBeInTheDocument()
    expect(router.state.location.search).toBe('?length=long')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Length' }), 'All lengths')
    expect(await screen.findByRole('article', { name: 'The day the oven burned' })).toBeVisible()
    expect(router.state.location.search).toBe('')
  })

  it('hides a rejected clip', async () => {
    const user = userEvent.setup()
    const highlights = makeHighlights()
    fakeApi({
      ...answers(highlights),
      'POST /candidates/b/reject': () => ({
        body: { ...highlights.candidates[1], status: 'rejected' },
      }),
    })
    renderApp(page)
    const card = within(await screen.findByRole('article', { name: 'Why bakeries fail' }))
    await user.click(card.getByRole('button', { name: 'Reject' }))
    await user.click(await screen.findByRole('radio', { name: 'Rejected 1' }))
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Undo' })).toBeInTheDocument()
  })

  it('ranks again with other weights', async () => {
    const user = userEvent.setup()
    const sent: Record<string, number>[] = []
    fakeApi({
      ...answers(makeHighlights()),
      'PATCH /highlights/run/weights': (body) => {
        sent.push(body as Record<string, number>)
        const changed = makeHighlights()
        changed.candidates.reverse()
        return { body: changed }
      },
    })
    renderApp(page)
    await screen.findByRole('article', { name: 'Why bakeries fail' })
    await user.click(screen.getByRole('button', { name: 'What matters most' }))
    expect(await screen.findByRole('slider', { name: 'Hook' })).toHaveValue('0.22')
    expect(screen.queryByRole('slider', { name: 'Topic' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Rank again' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(sent[0]).toMatchObject({ hook: 0.22, relevance: 0.05 })
    expect(screen.getAllByRole('article')[0]).toHaveAccessibleName('Why bakeries fail')
  })

  it('says clearly when the language model was not used', async () => {
    fakeApi({
      ...answers(makeHighlights({ measured_only: true })),
      'GET /highlights/options': () => ({
        body: {
          ...options,
          model_is_ready: false,
          problem: 'Ollama is not running.',
          fix: 'Open Ollama from the Start menu.',
        },
      }),
    })
    renderApp(page)
    expect(await screen.findByText('Only measured signals were used')).toBeInTheDocument()
    expect(await screen.findByText(/Ollama is not running/)).toBeInTheDocument()
  })

  it('starts a search with your wishes, and shows the result', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    let state: 'none' | 'working' | 'done' = 'none'
    const job = makeJob({
      stage: 'highlights',
      status: 'processing',
      progress: 0.4,
      message: 'Reading clip 8 of 20',
    })
    const missing = {
      error: { code: 'not_found', message: 'None.', details: {}, request_id: null },
    }
    fakeApi({
      ...answers(makeHighlights()),
      [`GET ${address}`]: () => ({
        body:
          state === 'working' ? { ...project, status: 'processing', jobs: [job] } : { ...project },
      }),
      [`GET ${address}/candidates`]: () =>
        state === 'done' ? { body: makeHighlights() } : { status: 404, body: missing },
      [`POST ${address}/highlights`]: (body) => {
        sent.push(body)
        state = 'working'
        return { status: 202, body: project }
      },
    })
    renderApp(page)
    await user.click(await screen.findByRole('button', { name: 'Find clips' }))
    expect(await screen.findByText(/is ready to judge the clips/)).toBeInTheDocument()
    const shortest = screen.getByLabelText('Shortest, in seconds')
    await user.clear(shortest)
    await user.type(shortest, '88')
    expect(screen.getByRole('alert')).toHaveTextContent('at least 5 seconds longer')
    await user.clear(shortest)
    await user.type(shortest, '20')
    await user.type(screen.getByLabelText(/Topic/), 'prices')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Find clips' }))
    expect(await screen.findByText('Reading clip 8 of 20')).toBeInTheDocument()
    expect(sent).toEqual([{ min_seconds: 20, max_seconds: 90, wanted: 10, topic: 'prices' }])
    state = 'done'
    expect(
      await screen.findByRole('article', { name: 'Why bakeries fail' }, { timeout: 4000 }),
    ).toBeInTheDocument()
  })

  it('asks for a transcript first', async () => {
    fakeApi({ 'GET /projects': () => ({ body: { items: [makeProject()], total: 1 } }) })
    renderApp('/clips')
    expect(await screen.findByText('No transcript yet')).toBeInTheDocument()
  })
})

describe('your own moments', () => {
  it('counts sentences in a row as one moment', () => {
    const stars = (text: string) => [...text].map((mark) => ({ is_starred: mark === '*' }))
    expect(countMoments(stars('..**.*..'))).toBe(2)
    expect(countMoments(stars('***'))).toBe(1)
    expect(countMoments([])).toBe(0)
  })
})
