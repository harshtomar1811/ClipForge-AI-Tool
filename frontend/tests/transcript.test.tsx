import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Segment, Transcript, Word } from '@/api/transcripts'
import { marksBeforeSegments } from '@/features/transcript/TranscriptPage'
import { findCurrent } from '@/features/transcript/usePlayback'
import { fakeApi, makeJob, makeProject, renderApp, sourceOptions } from './helpers'

const project = makeProject({ has_transcript: true, language: 'hinglish' })
const address = `/projects/${project.id}`

function makeSegment(
  id: string,
  start: number,
  speaker: string,
  text: string,
  changes: Partial<Segment> = {},
): Segment {
  const words = text.split(' ').map((word, index): Word => ({
    text: word,
    start_ms: start + index * 500,
    end_ms: start + index * 500 + 400,
    confidence: 0.9,
    filler: null,
  }))
  return {
    id,
    speaker_id: speaker,
    start_ms: start,
    end_ms: words.at(-1)!.end_ms,
    text,
    original_text: text,
    is_checked: false,
    is_starred: false,
    words,
    ...changes,
  }
}

function makeTranscript(changes: Partial<Transcript> = {}): Transcript {
  const second = makeSegment('s2', 4000, 'b', 'Mere paas laptop hai.')
  second.words[2]!.confidence = 0.2
  return {
    id: 't1',
    version: 1,
    versions: [1],
    created_at: '2026-12-27T12:00:00Z',
    language: 'hinglish',
    duration_ms: 95_000,
    speakers: [
      { id: 'a', position: 0, name: null, label: 'Speaker A' },
      { id: 'b', position: 1, name: null, label: 'Speaker B' },
    ],
    segments: [makeSegment('s1', 1000, 'a', 'Aaj hum baat karenge.'), second],
    marks: [{ kind: 'silence', start_ms: 2900, end_ms: 4000 }],
    runs: [{ model: 'Apex', device: 'Graphics card', seconds: 9, gpu_memory_mb: 2048, notes: [] }],
    accuracy: { checked_segments: 0, checked_words: 0, wrong_words: 0, word_error_rate: null },
    ...changes,
  }
}

const getProject = `GET ${address}`
const getTranscript = `GET ${address}/transcript`

function rowOf(text: string) {
  return screen.getByText(text).closest('li')!
}

describe('the transcript page', () => {
  const play = vi.fn(() => Promise.resolve())
  beforeEach(() => {
    play.mockClear()
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(play)
    Element.prototype.scrollIntoView = vi.fn()
  })

  it('shows sentences, speakers and silences, and plays from a word', async () => {
    fakeApi({
      [getProject]: () => ({ body: project }),
      [getTranscript]: () => ({ body: makeTranscript() }),
    })
    renderApp(`${address}/transcript`)
    await userEvent.click(await screen.findByText('laptop'))
    const video = screen.getByLabelText<HTMLVideoElement>('Preview of Interview')
    expect(video.currentTime).toBe(5)
    expect(play).toHaveBeenCalledOnce()
    expect(screen.getByText('1.1 s of silence')).toBeInTheDocument()
    expect(screen.getByText(/2.0 GB of graphics memory/)).toBeInTheDocument()

    act(() => void video.dispatchEvent(new Event('seeked')))
    expect(screen.getByText('laptop')).toHaveClass('bg-primary')
    expect(screen.getByText('hai.')).not.toHaveClass('bg-primary')
  })

  it('saves a correction and shows the measured accuracy', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    fakeApi({
      [getProject]: () => ({ body: project }),
      [getTranscript]: () => ({ body: makeTranscript() }),
      'PATCH /transcript/segments/s2': (body) => {
        sent.push(body)
        return {
          body: {
            segment: makeSegment('s2', 4000, 'b', 'Mere paas computer hai.', {
              original_text: 'Mere paas laptop hai.',
              is_checked: true,
            }),
            accuracy: {
              checked_segments: 1,
              checked_words: 4,
              wrong_words: 1,
              word_error_rate: 0.25,
            },
          },
        }
      },
    })
    renderApp(`${address}/transcript`)
    await screen.findByText('laptop')
    const row = within(rowOf('laptop'))
    await user.click(row.getByRole('button', { name: 'Correct this sentence' }))
    const field = row.getByLabelText('Corrected text')
    expect(field).toHaveFocus()
    await user.clear(field)
    await user.type(field, 'Mere paas computer hai.{Enter}')
    expect(await screen.findByText('computer')).toBeInTheDocument()
    expect(screen.queryByLabelText('Corrected text')).not.toBeInTheDocument()
    expect(sent).toEqual([{ text: 'Mere paas computer hai.' }])
    expect(screen.getByText('25.0%')).toBeInTheDocument()
  })

  it('keeps your text when saving fails', async () => {
    const user = userEvent.setup()
    fakeApi({
      [getProject]: () => ({ body: project }),
      [getTranscript]: () => ({ body: makeTranscript() }),
      'PATCH /transcript/segments/s1': () => ({
        status: 500,
        body: { error: { code: 'internal', message: 'Something went wrong.', fix: '' } },
      }),
    })
    renderApp(`${address}/transcript`)
    await screen.findByText('laptop')
    const row = within(rowOf('karenge.'))
    await user.click(row.getByRole('button', { name: 'Correct this sentence' }))
    await user.type(row.getByLabelText('Corrected text'), ' New{Enter}')
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByLabelText('Corrected text')).toHaveValue('Aaj hum baat karenge. New')
  })

  it('finds sentences by text and by unsure words', async () => {
    const user = userEvent.setup()
    fakeApi({
      [getProject]: () => ({ body: project }),
      [getTranscript]: () => ({ body: makeTranscript() }),
    })
    renderApp(`${address}/transcript`)
    await screen.findByText('laptop')
    await user.click(screen.getByRole('radio', { name: 'Unsure' }))
    expect(screen.getByText('laptop')).toBeInTheDocument()
    expect(screen.queryByText('karenge.')).not.toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'All' }))
    await user.type(screen.getByLabelText('Search in the transcript'), 'KARENGE')
    await waitFor(() => expect(screen.queryByText('laptop')).not.toBeInTheDocument())
    expect(screen.getByText('karenge.')).toBeInTheDocument()
  })

  it('marks a moment from the first star to the last one', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    fakeApi({
      [getProject]: () => ({ body: project }),
      [getTranscript]: () => ({ body: makeTranscript() }),
      'POST /transcript/segments/s1/star': (body) => {
        sent.push(body)
        return { body: { is_starred: true, segment_ids: ['s1'] } }
      },
      'POST /transcript/segments/s2/star': (body) => {
        sent.push(body)
        return { body: { is_starred: true, segment_ids: ['s1', 's2'] } }
      },
    })
    renderApp(`${address}/transcript`)
    await screen.findByText('laptop')
    await user.click(within(rowOf('karenge.')).getByRole('button', { name: 'Star' }))
    await user.keyboard('{Shift>}')
    await user.click(within(rowOf('laptop')).getByRole('button', { name: 'Star' }))
    await user.keyboard('{/Shift}')
    expect(sent).toEqual([
      { is_starred: true, through: null },
      { is_starred: true, through: 's1' },
    ])
    const stars = await screen.findAllByRole('button', { name: 'Star', pressed: true })
    expect(stars).toHaveLength(2)
    expect(screen.getByText('moment marked')).toBeInTheDocument()
  })

  it('exports the version you look at', async () => {
    const transcript = makeTranscript({ version: 2, versions: [2, 1] })
    fakeApi({
      [getProject]: () => ({ body: project }),
      [getTranscript]: () => ({ body: transcript }),
    })
    renderApp(`${address}/transcript`)
    expect(await screen.findByRole('link', { name: 'Download as SRT' })).toHaveAttribute(
      'href',
      `/api/v1${address}/transcript/export?format=srt&version=2`,
    )
    expect(screen.getByLabelText('Version')).toHaveValue('2')
  })

  it('loads the transcript when the work has finished', async () => {
    let isFinished = false
    const job = makeJob({ stage: 'transcribe', label: 'Write down the words', message: 'Half' })
    const working = makeProject({
      status: 'processing',
      jobs: [{ ...job, status: 'processing', progress: 0.5 }],
    })
    fakeApi({
      [getProject]: () => ({ body: isFinished ? project : working }),
      [getTranscript]: () => ({ body: makeTranscript() }),
    })
    renderApp(`${address}/transcript`)
    expect(await screen.findByText('Write down the words: Half')).toBeInTheDocument()
    isFinished = true
    expect(await screen.findByText('laptop', undefined, { timeout: 4000 })).toBeInTheDocument()
    expect(screen.queryByText('Write down the words: Half')).not.toBeInTheDocument()
  })
})

describe('making a transcript', () => {
  it('asks for the language on an older project', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    fakeApi({
      [getProject]: () => ({ body: makeProject({ language: null }) }),
      'GET /projects/source-options': () => ({ body: sourceOptions }),
      [`POST ${address}/transcribe`]: (body) => {
        sent.push(body)
        return { status: 202, body: project }
      },
    })
    renderApp(address)
    await user.click(await screen.findByRole('button', { name: 'Make the transcript' }))
    await user.selectOptions(screen.getByLabelText('Spoken language'), 'Hinglish')
    await user.selectOptions(screen.getByLabelText('People who speak'), '2 people')
    await user.click(screen.getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(sent).toEqual([{ language: 'hinglish', speaker_count: 2 }]))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('says which model is missing', async () => {
    const speech = { languages: [], can_detect_language: false, can_separate_speakers: false }
    fakeApi({ 'GET /projects/source-options': () => ({ body: { ...sourceOptions, speech } }) })
    renderApp('/new')
    expect(await screen.findByText(/is not installed yet/)).toBeInTheDocument()
  })
})

describe('the sorting helpers', () => {
  it('finds the last item that has started', () => {
    const items = [{ start_ms: 100 }, { start_ms: 200 }, { start_ms: 300 }]
    expect([0, 100, 250, 900].map((time) => findCurrent(items, time))).toEqual([-1, 0, 1, 2])
    expect(findCurrent([], 5)).toBe(-1)
  })

  it('puts a mark before the next sentence, and leaves out marks inside one', () => {
    const { segments, marks } = makeTranscript()
    const inside = { kind: 'silence', start_ms: 1200, end_ms: 1800 } as const
    const last = { kind: 'silence', start_ms: 20_000, end_ms: 30_000 } as const
    const sorted = marksBeforeSegments(segments, [inside, ...marks, last])
    expect([...sorted]).toEqual([['s2', marks]])
  })
})
