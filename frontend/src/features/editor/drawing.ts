import type { CaptionStyle, FontInfo } from '@/api/editor'
import type { Plan } from '@/api/exports'

/**
 * Draws captions and headline over the preview.
 *
 * What is shown, when, in which rows, and how large: all of that comes from the plan of
 * the backend. Only the drawing happens here, with the same fonts and the same rules as in
 * the ASS file (backend: engines/edit/ass.py). The browser tests compare both.
 */
type Painter = CanvasRenderingContext2D
type Size = { width: number; height: number }
type Line = Plan['captions'][number]
type Word = Line['rows'][number][number]

export type Fonts = Map<string, FontInfo>

// As in ass.py.
const PLATE_SPACE = 0.35
const BOX_ACROSS = 0.2
const BOX_DOWN = 0.02
const SHADOW_ALPHA = 0.65
const GROW_MS = 90
const SMALL = 0.86
const FADE_MS = 200

export const fontFamily = (name: string) => `clipforge-${name}`

/** The caption file counts in hundredths of a second and rounds down. */
const rounded = (time: number) => Math.floor(time / 10) * 10
/** The time of a picture is a fraction, and can be a tiny bit too early. */
const TINY_MS = 0.5

/** The line at this moment, and the word that is spoken. */
export function captionAt(captions: Plan['captions'], moment: number) {
  const time = moment + TINY_MS
  const line = captions.find(
    ({ start_ms, end_ms }) => time >= rounded(start_ms) && time < rounded(end_ms),
  )
  if (!line) return null
  const words = line.rows.flat()
  const current = words.findLast((word) => rounded(word.start_ms) <= time) ?? words[0]
  return { line, current: current ?? null }
}

export function drawCaptions(
  painter: Painter,
  { width, height }: Size,
  plan: Plan,
  fonts: Fonts,
  time: number,
) {
  const { style } = plan
  const font = style && fonts.get(style.font)
  const shown = captionAt(plan.captions, time)
  if (!style || !font || !shown) return
  const { line, current } = shown
  const grown = style.animated ? Math.min(1, (time - line.start_ms) / GROW_MS) : 1
  const size = style.size * height * line.scale * (SMALL + (1 - SMALL) * grown)
  const rowHeight = size * (font.ascent + font.descent)
  const block = rowHeight * line.rows.length
  const bottom = line.position === null ? (height + block) / 2 : line.position * height

  painter.save()
  prepare(painter, style.font, size)
  const space = painter.measureText(' ').width
  const rows = line.rows.map((words, index) => {
    const widths = words.map((word) => painter.measureText(word.text).width)
    const total = widths.reduce((sum, value) => sum + value, 0) + space * (words.length - 1)
    let x = (width - total) / 2
    const top = bottom - (line.rows.length - index) * rowHeight
    return {
      total,
      baseline: top + size * font.ascent,
      words: words.map((word, i) => {
        const place = { word, x, top, width: widths[i]! }
        x += widths[i]! + space
        return place
      }),
    }
  })

  if (style.plate > 0) {
    const widest = Math.max(...rows.map((row) => row.total))
    const edge = PLATE_SPACE * style.size * height
    painter.globalAlpha = style.plate
    painter.fillStyle = style.plate_colour
    painter.fillRect(
      (width - widest) / 2 - edge,
      bottom - block - edge,
      widest + 2 * edge,
      block + 2 * edge,
    )
    painter.globalAlpha = 1
  }
  if (style.highlight === 'box') {
    const across = BOX_ACROSS * style.size * height
    const down = BOX_DOWN * style.size * height
    painter.fillStyle = style.highlight_colour
    for (const { word, x, top, width: wide } of rows.flatMap((row) => row.words)) {
      if (word !== current) continue
      painter.fillRect(x - across, top - down, wide + 2 * across, rowHeight + 2 * down)
    }
  }

  const each = (draw: (text: string, x: number, y: number, word: Word) => void) => {
    for (const row of rows) {
      for (const { word, x } of row.words) draw(word.text, x, row.baseline, word)
    }
  }
  const outline = 2 * style.outline * height
  painter.lineJoin = 'round'
  painter.lineWidth = outline
  if (style.shadow > 0 && style.plate === 0) {
    const away = style.shadow * height
    painter.globalAlpha = SHADOW_ALPHA
    painter.fillStyle = painter.strokeStyle = style.outline_colour
    each((text, x, y) => {
      if (outline > 0) painter.strokeText(text, x + away, y + away)
      painter.fillText(text, x + away, y + away)
    })
    painter.globalAlpha = 1
  }
  if (outline > 0) {
    painter.strokeStyle = style.outline_colour
    each((text, x, y) => painter.strokeText(text, x, y))
  }
  each((text, x, y, word) => {
    painter.fillStyle = colourOf(word, word === current, style)
    painter.fillText(text, x, y)
  })
  painter.restore()
}

function colourOf(word: Word, isCurrent: boolean, style: CaptionStyle) {
  if (isCurrent && style.highlight === 'colour') return style.highlight_colour
  return (word.is_strong && style.strong_colour) || style.colour
}

export function drawHeadline(
  painter: Painter,
  { width, height }: Size,
  headline: Plan['headline'],
  fonts: Fonts,
  time: number,
) {
  const font = headline && fonts.get(headline.font)
  if (!headline || !font || time >= headline.end_ms) return
  const size = headline.size * height
  const rowHeight = size * (font.ascent + font.descent)
  const top = headline.top * height
  const edge = headline.space * height

  painter.save()
  prepare(painter, headline.font, size)
  painter.globalAlpha = Math.min(1, (headline.end_ms - time) / FADE_MS)
  const widths = headline.rows.map((row) => painter.measureText(row).width)
  const widest = Math.max(...widths)
  painter.fillStyle = headline.plate_colour
  painter.fillRect(
    (width - widest) / 2 - edge,
    top - edge,
    widest + 2 * edge,
    rowHeight * headline.rows.length + 2 * edge,
  )
  painter.fillStyle = headline.colour
  headline.rows.forEach((row, index) => {
    painter.fillText(
      row,
      (width - widths[index]!) / 2,
      top + index * rowHeight + size * font.ascent,
    )
  })
  painter.restore()
}

function prepare(painter: Painter, font: string, size: number) {
  painter.font = `${size}px "${fontFamily(font)}"`
  painter.textBaseline = 'alphabetic'
  painter.textAlign = 'left'
  // The caption drawer of FFmpeg does not move pairs of letters closer together.
  painter.fontKerning = 'none'
}

// Slow zooms, as in graph.py

const ZOOM_X = 0.5
const ZOOM_Y = 0.36
const BACK_MS = 1_000

/** How much closer the picture is at a moment of the video, and around which point. */
export function zoomAt(plan: Plan, part: Plan['parts'][number] | undefined, time: number) {
  let factor = 1
  for (const zoom of plan.zooms) {
    if (!part || zoom.start_ms < part.start_ms || zoom.start_ms >= part.end_ms) continue
    const closer = ease((time - zoom.start_ms) / (zoom.end_ms - zoom.start_ms))
    const back = ease((time - zoom.until_ms) / BACK_MS)
    factor += (zoom.factor - 1) * (closer - back)
  }
  return { factor, x: ZOOM_X, y: ZOOM_Y }
}

function ease(part: number) {
  return 0.5 - 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, part)))
}
