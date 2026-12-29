import { describe, expect, it } from 'vitest'

import type { TimelineWord } from '@/api/editor'
import type { Choices, Cut } from '@/api/exports'
import { captionAt } from '@/features/editor/drawing'
import {
  addSpan,
  endPoints,
  nearClipTime,
  neighbour,
  pieceAt,
  removeSpan,
  startPoints,
  toClipTime,
  toVideoTime,
} from '@/features/editor/time'
import { isCutOut, putBack } from '@/features/editor/useEditorState'

const span = (start_ms: number, end_ms: number) => ({ start_ms, end_ms })
const word = (text: string, start: number, end: number): TimelineWord => ({
  text,
  filler: null,
  ...span(start, end),
})

const pieces = [
  { ...span(1_000, 3_000), at_ms: 0 },
  { ...span(4_000, 5_000), at_ms: 2_000 },
]

describe('times of the video and of the clip', () => {
  it('knows what was cut out', () => {
    expect([1_000, 2_999, 3_500, 4_000, 5_000, 0].map((time) => toClipTime(pieces, time))).toEqual([
      0,
      1_999,
      null,
      2_000,
      null,
      null,
    ])
    expect(nearClipTime(pieces, 3_500)).toBe(2_000)
    expect(nearClipTime(pieces, 9_000)).toBe(3_000)
    expect([0, 3_500, 9_000].map((time) => pieceAt(pieces, time))).toEqual([0, 1, 1])
  })

  it('finds the way back', () => {
    for (const time of [0, 1_500, 2_000, 2_999]) {
      expect(toClipTime(pieces, toVideoTime(pieces, time))).toBeCloseTo(time)
    }
    expect(toVideoTime(pieces, 99_999)).toBe(4_999)
  })
})

describe('good places for the borders', () => {
  const words = [word('One', 500, 900), word('two', 900, 1_200), word('three', 2_000, 2_400)]
  const all = span(0, 10_000)

  it('leaves a little air, but never touches the word beside it', () => {
    expect(startPoints(words, all)).toEqual([380, 900, 1_880])
    expect(endPoints(words, all)).toEqual([900, 1_400, 2_600])
  })

  it('goes from one to the next', () => {
    const points = startPoints(words, all)
    expect(neighbour(points, 900, 1)).toBe(1_880)
    expect(neighbour(points, 900, -1)).toBe(380)
    expect(neighbour(points, 380, -1)).toBe(380)
  })
})

describe('cutting and putting back', () => {
  const words = [0, 1, 2, 3, 4].map((n) => word(`w${n}`, n * 1_000, n * 1_000 + 800))
  const cut = (kind: Cut['kind'], start: number, end: number): Cut => ({
    ...span(start, end),
    key: `${kind}:${start}`,
    kind,
    text: '',
    is_on: true,
    is_rough: false,
  })
  const choices = { removed: [span(1_000, 3_800)], switched: [] as string[] } as Choices

  it('joins pieces that touch', () => {
    expect(addSpan([span(5, 9), span(0, 2)], span(2, 5))).toEqual([span(0, 9)])
    expect(removeSpan([span(0, 9)], span(3, 5))).toEqual([span(0, 3), span(5, 9)])
  })

  it('puts one word back and leaves its neighbours out', () => {
    const own = [cut('own', 1_000, 3_800)]
    expect(isCutOut(span(2_000, 2_800), words, own)).toBe(true)
    expect(isCutOut(span(0, 2_800), words, own)).toBe(false)
    expect(putBack(choices, span(2_000, 2_800), words, own).removed).toEqual([
      span(1_000, 2_000),
      span(2_800, 3_800),
    ])
    // At the edge, no small rest without a word stays behind.
    expect(putBack(choices, span(1_000, 1_800), words, own).removed).toEqual([span(1_800, 3_800)])
    expect(putBack(choices, span(1_000, 3_800), words, own).removed).toEqual([])
  })

  it('switches automatic cuts off', () => {
    const cuts = [cut('silence', 5_000, 6_000), cut('sound', 8_000, 8_300)]
    expect(putBack(choices, span(5_000, 6_000), words, cuts)).toEqual({
      removed: choices.removed,
      switched: ['silence:5000'],
    })
  })
})

describe('captions', () => {
  const shown = (text: string, start_ms: number, end_ms: number) => ({
    text,
    is_strong: false,
    ...span(start_ms, end_ms),
  })
  const line = {
    rows: [[shown('One', 100, 400), shown('two', 495, 800)]],
    ...span(100, 1_000),
    scale: 1,
    position: 0.7,
  }

  it('shows the word that is spoken, and counts in hundredths like the export', () => {
    const at = (time: number) => captionAt([line], time)?.current?.text
    expect([99, 100, 489, 490, 999, 1_000].map(at)).toEqual([
      undefined,
      'One',
      'One',
      'two',
      'two',
      undefined,
    ])
  })
})
