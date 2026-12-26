import { describe, expect, it } from 'vitest'

import { formatBytes, formatDuration, formatHours } from '@/lib/format'

describe('format', () => {
  it.each([
    [0, '0:00'],
    [59_600, '1:00'],
    [95_000, '1:35'],
    [3_725_000, '1:02:05'],
  ])('writes %i ms as %s', (milliseconds, text) => {
    expect(formatDuration(milliseconds)).toBe(text)
  })

  it.each([
    [0, '0 min'],
    [20_000, '20 s'],
    [45 * 60_000, '45 min'],
    [125 * 60_000, '2 h 5 min'],
  ])('writes a total of %i ms as %s', (milliseconds, text) => {
    expect(formatHours(milliseconds)).toBe(text)
  })

  it.each([
    [500, '500 bytes'],
    [18_000, '18 KB'],
    [1.5 * 1024 ** 2, '1.5 MB'],
    [160 * 1024 ** 2, '160 MB'],
    [10 * 1024 ** 3, '10 GB'],
  ])('writes %i bytes as %s', (bytes, text) => {
    expect(formatBytes(bytes)).toBe(text)
  })
})
