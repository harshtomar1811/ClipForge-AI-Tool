import { describe, expect, it } from 'vitest'

import type { Candidate } from '@/api/highlights'
import { applyFilters, readFilters } from '@/features/clips/filters'
import { formatAgo, formatMoment } from '@/lib/format'

const sources = import.meta.glob('../src/**/*.{ts,tsx}', {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

describe('the design', () => {
  it('uses tokens, and no raw colours', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(80)
    const raw = /#[0-9a-f]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|oklch|lab)\(/i
    const palette =
      /\b(?:bg|text|border|ring|fill|stroke|from|to|via|accent|decoration)-(?:red|blue|green|slate|gray|zinc|purple|violet|yellow|orange|pink|white|black)-?\d*\b/
    const found = Object.entries(sources)
      .filter(([path]) => !path.includes('/api/schema'))
      .flatMap(([path, text]) =>
        text
          .split('\n')
          .filter((line) => raw.test(line.replace(/&#\w+;/g, '')) || palette.test(line))
          .map((line) => `${path}: ${line.trim()}`),
      )
    expect(found).toEqual([])
  })
})

describe('filters of the clip gallery', () => {
  const make = (id: string, start: number, seconds: number, total: number) =>
    ({ id, start_ms: start, end_ms: start + seconds * 1_000, total }) as Candidate
  const clips = [make('a', 90_000, 20, 88), make('b', 10_000, 45, 74), make('c', 50_000, 70, 61)]
  const ids = (query: string) =>
    applyFilters(clips, readFilters(new URLSearchParams(query))).map((clip) => clip.id)

  it('sorts and filters by what stands in the address', () => {
    expect(ids('')).toEqual(['a', 'b', 'c'])
    expect(ids('sort=time')).toEqual(['b', 'c', 'a'])
    expect(ids('length=medium')).toEqual(['b'])
    expect(ids('score=60&length=long')).toEqual(['c'])
    expect(ids('score=75')).toEqual(['a'])
    // Somebody typed nonsense into the address.
    expect(ids('sort=constructor&score=0&length=x')).toEqual(['a', 'b', 'c'])
  })
})

describe('times in words', () => {
  it('writes moments with tenths and dates with distance', () => {
    expect([0, 83_456, 59_960].map(formatMoment)).toEqual(['0:00.0', '1:23.5', '1:00.0'])
    const now = Date.parse('2026-12-29T12:00:00Z')
    expect(formatAgo('2026-12-29T11:59:30Z', now)).toBe('just now')
    expect(formatAgo('2026-12-29T10:30:00Z', now)).toBe('1 hour ago')
    expect(formatAgo('2026-12-26T12:00:00Z', now)).toBe('3 days ago')
  })
})
