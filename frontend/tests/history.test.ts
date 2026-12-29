import { describe, expect, it } from 'vitest'

import type { PartSnapshot } from '@/api/editor'
import type { Choices } from '@/api/exports'
import {
  MOST_STEPS,
  reduceHistory,
  startHistory,
  type History,
  type HistoryAction,
} from '@/features/editor/history'

const choices = { headline: '', captions: 'bold', start_ms: 0, end_ms: 9_000 } as Choices
const run = (state: History, ...actions: HistoryAction[]) => actions.reduce(reduceHistory, state)
const headline = (text: string, merge?: string): HistoryAction => ({
  type: 'change',
  changes: { headline: text },
  merge,
})
const layout = (name: string) => [{ layout: name }] as unknown as PartSnapshot[]

describe('undo', () => {
  it('goes back at least 50 changes, and forward again', () => {
    const texts = Array.from({ length: 120 }, (_, index) => `Text ${index}`)
    let state = run(startHistory(choices), ...texts.map((text) => headline(text)))
    for (let step = 0; step < 120; step += 1) state = run(state, { type: 'undo' })
    expect(state.present.choices).toEqual(choices)
    expect(run(state, { type: 'undo' })).toBe(state)
    state = run(state, { type: 'redo' }, { type: 'redo' })
    expect(state.present.choices.headline).toBe('Text 1')
    // Something new makes the old way forward disappear.
    expect(run(state, headline('Another way')).future).toEqual([])
  })

  it('does not grow without an end', () => {
    const many = Array.from({ length: MOST_STEPS + 50 }, (_, index) => headline(String(index)))
    expect(run(startHistory(choices), ...many).past).toHaveLength(MOST_STEPS)
  })

  it('takes typed letters as one step, until you pause', () => {
    const state = run(
      startHistory(choices),
      headline('B', 'headline'),
      headline('Br', 'headline'),
      headline('Bre', 'headline'),
      { type: 'settle' },
      headline('Bread', 'headline'),
      { type: 'change', changes: { captions: 'calm' } },
    )
    expect(state.past.map((edit) => edit.choices.headline)).toEqual(['', 'Bre', 'Bread'])
  })

  it('ignores a change that changes nothing', () => {
    const state = startHistory(choices)
    expect(run(state, { type: 'change', changes: { captions: 'bold' } })).toBe(state)
  })

  it('brings old layouts back in the right order', () => {
    const [a, b, c] = [layout('single'), layout('fit'), layout('centre')]
    let state = run(
      startHistory(choices),
      headline('First'),
      { type: 'crop', before: a, after: b },
      headline('Second'),
      { type: 'crop', before: b, after: c },
    )
    const seen = []
    while (state.past.length > 0) {
      state = run(state, { type: 'undo' })
      seen.push([state.present.choices.headline, state.present.parts])
    }
    // Before the first change of the frame, the layouts were the first ones as well.
    expect(seen).toEqual([
      ['Second', b],
      ['First', b],
      ['First', a],
      ['', a],
    ])
    // A new search for faces makes all old layouts useless. The rest of the history stays.
    state = run(state, { type: 'redo' }, { type: 'reframed' })
    expect(state.present).toEqual({ choices: { ...choices, headline: 'First' }, parts: null })
    expect(state.future.every((edit) => edit.parts === null)).toBe(true)
  })
})
