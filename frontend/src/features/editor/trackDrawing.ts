import type { Timeline, TimelineWord } from '@/api/editor'
import type { Plan } from '@/api/exports'
import { cutAt } from '@/features/editor/useEditorState'
import type { Span } from '@/features/editor/time'
import { formatDuration } from '@/lib/format'
import { token } from '@/lib/tokens'

const HEIGHT = 96
const RULER = 16
const WORDS = 24
/** Below this width of a second, words would only be dots. */
const READABLE = 0.09

type Track = {
  timeline: Timeline
  words: TimelineWord[]
  plan: Plan
  clip: Span
  /** The visible part, in pixels. */
  width: number
  scale: number
  scrolled: number
}

/**
 * Draws only the visible part of the timeline. A canvas for three minutes at the largest
 * zoom would be 40,000 pixels wide, and browsers refuse that.
 */
export function drawTrack(painter: CanvasRenderingContext2D, track: Track) {
  const { timeline, width, scale, scrolled } = track
  const ratio = window.devicePixelRatio || 1
  const { canvas } = painter
  canvas.width = Math.round(width * ratio)
  canvas.height = Math.round(HEIGHT * ratio)
  canvas.style.width = `${width}px`
  painter.setTransform(ratio, 0, 0, ratio, 0, 0)
  const timeAt = (x: number) => timeline.start_ms + (x + scrolled) / scale
  const placeOf = (time: number) => (time - timeline.start_ms) * scale - scrolled

  drawRuler(painter, track, timeAt, placeOf)
  drawWaves(painter, track, timeAt)
  painter.fillStyle = token('muted-foreground')
  for (const cut of timeline.camera_cuts) {
    const x = placeOf(cut)
    if (x >= 0 && x <= width) painter.fillRect(x, RULER - 4, 1, 8)
  }
  if (scale >= READABLE) drawWords(painter, track, placeOf)
}

function drawRuler(
  painter: CanvasRenderingContext2D,
  { width, scale }: Track,
  timeAt: (x: number) => number,
  placeOf: (time: number) => number,
) {
  // About one number every 90 pixels.
  const wanted = 90 / scale / 1000
  const step = [1, 2, 5, 10, 15, 30, 60].find((seconds) => seconds >= wanted) ?? 60
  painter.font = '10px "Inter Variable", system-ui, sans-serif'
  painter.textBaseline = 'middle'
  painter.fillStyle = token('muted-foreground')
  const last = timeAt(width) / 1000
  for (let second = Math.ceil(timeAt(0) / 1000 / step) * step; second <= last; second += step) {
    const x = placeOf(second * 1000)
    painter.fillRect(x, 0, 1, 5)
    painter.fillText(formatDuration(second * 1000), x + 4, 7)
  }
}

function drawWaves(
  painter: CanvasRenderingContext2D,
  { timeline, clip, width }: Track,
  timeAt: (x: number) => number,
) {
  const { peaks, step_ms } = timeline
  if (peaks.length === 0) return
  // A quiet recording fills the track as well.
  const loudest = Math.max(8, ...peaks)
  const middle = (RULER + HEIGHT - WORDS) / 2
  const room = (HEIGHT - WORDS - RULER) / 2 - 2
  const [bright, dim] = [token('primary-text'), token('input')]
  for (let x = 0; x < width; x += 3) {
    const first = Math.floor((timeAt(x) - timeline.start_ms) / step_ms)
    const end = Math.max(first + 1, Math.floor((timeAt(x + 3) - timeline.start_ms) / step_ms))
    let peak = 0
    for (let i = Math.max(0, first); i < end && i < peaks.length; i += 1) {
      peak = Math.max(peak, peaks[i]!)
    }
    const time = timeAt(x)
    painter.fillStyle = time >= clip.start_ms && time < clip.end_ms ? bright : dim
    const reach = Math.max(1, (peak / loudest) * room)
    painter.fillRect(x, middle - reach, 2, 2 * reach)
  }
}

function drawWords(
  painter: CanvasRenderingContext2D,
  { words, plan, width, scale }: Track,
  placeOf: (time: number) => number,
) {
  painter.font = '12px "Inter Variable", "Nirmala UI", "Noto Sans Devanagari", sans-serif'
  const y = HEIGHT - WORDS / 2
  for (const word of words) {
    const x = placeOf(word.start_ms)
    const room = (word.end_ms - word.start_ms) * scale
    if (x + room < 0 || x > width) continue
    const isCut = cutAt(plan.cuts, word) !== undefined
    painter.fillStyle = token('border')
    painter.fillRect(x, HEIGHT - WORDS + 4, 1, WORDS - 8)
    painter.fillStyle = token(isCut ? 'muted-foreground' : 'foreground')
    painter.globalAlpha = isCut ? 0.6 : 1
    painter.save()
    painter.beginPath()
    painter.rect(x, HEIGHT - WORDS, room - 1, WORDS)
    painter.clip()
    painter.fillText(word.text, x + 4, y)
    painter.restore()
    painter.globalAlpha = 1
  }
}
