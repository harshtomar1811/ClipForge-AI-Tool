import type { Candidate } from '@/api/highlights'

export const SORTINGS = {
  best: 'Best first',
  time: 'By time',
  short: 'Shortest first',
} as const

export const LENGTHS = {
  all: 'All lengths',
  short: 'Up to 30 s',
  medium: '30 to 60 s',
  long: 'Over 60 s',
} as const

export const SCORES = { all: 'All scores', 60: '60 or more', 75: '75 or more' } as const

export type Filters = {
  sorting: keyof typeof SORTINGS
  length: keyof typeof LENGTHS
  score: keyof typeof SCORES
}

function choose<Options extends object>(
  options: Options,
  value: string | null,
  first: keyof Options,
) {
  return value !== null && Object.hasOwn(options, value) ? (value as keyof Options) : first
}

/** From the address of the page. Anything unknown there counts as "all". */
export function readFilters(query: URLSearchParams): Filters {
  return {
    sorting: choose(SORTINGS, query.get('sort'), 'best'),
    length: choose(LENGTHS, query.get('length'), 'all'),
    score: choose(SCORES, query.get('score'), 'all'),
  }
}

export function applyFilters(clips: Candidate[], { sorting, length, score }: Filters) {
  const lengthOf = (clip: Candidate) => clip.end_ms - clip.start_ms
  const fits = (clip: Candidate) => {
    const seconds = lengthOf(clip) / 1000
    if (score !== 'all' && clip.total < Number(score)) return false
    if (length === 'short') return seconds <= 30
    if (length === 'medium') return seconds > 30 && seconds <= 60
    if (length === 'long') return seconds > 60
    return true
  }
  const shown = clips.filter(fits)
  if (sorting === 'time') return shown.toSorted((a, b) => a.start_ms - b.start_ms)
  if (sorting === 'short') return shown.toSorted((a, b) => lengthOf(a) - lengthOf(b))
  return shown
}
