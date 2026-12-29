import type { Timeline, TimelineWord } from '@/api/editor'
import type { Plan } from '@/api/exports'

export type Piece = Plan['pieces'][number]
export type Span = { start_ms: number; end_ms: number }

/** The number of the piece that contains this moment, or of the next one. */
export function pieceAt(pieces: Piece[], time: number) {
  const index = pieces.findIndex((piece) => time < piece.end_ms)
  return index === -1 ? pieces.length - 1 : index
}

/** When a moment of the video is shown in the finished clip. Null: it was cut out. */
export function toClipTime(pieces: Piece[], time: number): number | null {
  const piece = pieces.find(({ start_ms, end_ms }) => time >= start_ms - 1 && time < end_ms)
  return piece ? piece.at_ms + Math.max(0, time - piece.start_ms) : null
}

/** Like `toClipTime`. For a moment that was cut out: where the cut is. */
export function nearClipTime(pieces: Piece[], time: number): number {
  const piece = pieces[pieceAt(pieces, time)]
  if (!piece) return 0
  const inside = Math.min(Math.max(0, time - piece.start_ms), piece.end_ms - piece.start_ms)
  return piece.at_ms + inside
}

export function toVideoTime(pieces: Piece[], clipTime: number): number {
  const piece = pieces.findLast(({ at_ms }) => at_ms <= clipTime) ?? pieces[0]
  if (!piece) return 0
  return Math.min(piece.end_ms - 1, piece.start_ms + Math.max(0, clipTime - piece.at_ms))
}

export const middleOf = ({ start_ms, end_ms }: Span) => (start_ms + end_ms) / 2

export function contains(span: Span, word: Span) {
  const middle = middleOf(word)
  return middle >= span.start_ms && middle < span.end_ms
}

export function allWords(timeline: Timeline | undefined): TimelineWord[] {
  return timeline?.sentences.flatMap((sentence) => sentence.words) ?? []
}

// Trimming

/** A clip should not begin with half a breath, and its last word may fade away. */
const BEFORE_MS = 120
const AFTER_MS = 200

/** Good places for the first moment of a clip: shortly before each word. */
export function startPoints(words: TimelineWord[], { start_ms }: Span): number[] {
  return words
    .map((word, index) =>
      Math.max(words[index - 1]?.end_ms ?? start_ms, word.start_ms - BEFORE_MS, start_ms),
    )
    .map((time, index) => Math.min(time, words[index]!.start_ms))
}

/** Good places for the last moment of a clip: shortly after each word. */
export function endPoints(words: TimelineWord[], { end_ms }: Span): number[] {
  return words
    .map((word, index) =>
      Math.min(words[index + 1]?.start_ms ?? end_ms, word.end_ms + AFTER_MS, end_ms),
    )
    .map((time, index) => Math.max(time, words[index]!.end_ms))
}

export function nearest(points: number[], time: number, otherwise = time): number {
  let best = otherwise
  let distance = Infinity
  for (const point of points) {
    if (Math.abs(point - time) < distance) {
      best = point
      distance = Math.abs(point - time)
    }
  }
  return best
}

/** The next good place to the left or to the right. */
export function neighbour(points: number[], time: number, direction: -1 | 1): number {
  const beyond =
    direction === 1
      ? points.filter((point) => point > time + 1)
      : points.filter((point) => point < time - 1)
  return nearest(beyond, time)
}

// Pieces that you took out

/** Add a piece, and join it with others that touch it. */
export function addSpan(spans: Span[], added: Span): Span[] {
  const joined: Span[] = []
  for (const span of [...spans, added].toSorted((a, b) => a.start_ms - b.start_ms)) {
    const last = joined.at(-1)
    if (last && span.start_ms <= last.end_ms) {
      joined[joined.length - 1] = {
        start_ms: last.start_ms,
        end_ms: Math.max(last.end_ms, span.end_ms),
      }
    } else {
      joined.push({ start_ms: span.start_ms, end_ms: span.end_ms })
    }
  }
  return joined
}

/** Put a piece back. What is left of others stays cut out. */
export function removeSpan(spans: Span[], removed: Span): Span[] {
  return spans.flatMap((span) => {
    if (span.end_ms <= removed.start_ms || span.start_ms >= removed.end_ms) return [span]
    return [
      { start_ms: span.start_ms, end_ms: removed.start_ms },
      { start_ms: removed.end_ms, end_ms: span.end_ms },
    ].filter((rest) => rest.end_ms > rest.start_ms)
  })
}
