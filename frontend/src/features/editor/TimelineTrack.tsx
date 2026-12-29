import { ZoomInIcon, ZoomOutIcon } from 'lucide-react'
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react'

import type { Timeline, TimelineWord } from '@/api/editor'
import type { Cut } from '@/api/exports'
import { Button } from '@/components/ui/button'
import type { Clock } from '@/features/editor/clock'
import { useEditor } from '@/features/editor/editorContext'
import {
  endPoints,
  nearest,
  neighbour,
  startPoints,
  toClipTime,
  type Span,
} from '@/features/editor/time'
import { describeCut } from '@/features/editor/describeCut'
import { drawTrack } from '@/features/editor/trackDrawing'
import { formatMoment } from '@/lib/format'
import { cn } from '@/lib/utils'

/** So wide can one second get, in pixels. Then every word has enough space. */
const WIDEST_SECOND = 220
const ZOOM_STEP = 1.6
/** One picture at 25 pictures a second. */
const PICTURE_MS = 40
/** A finger or a mouse is never completely still. */
const CLICK_PIXELS = 4
const SNAP_PIXELS = 9

/** The whole surroundings of the clip from left to right: waves, words, cuts and borders. */
export function TimelineTrack({ words, className }: { words: TimelineWord[]; className?: string }) {
  const editor = useEditor()
  const { timeline, choices, plan, clock, preview, selection, select, showMore } = editor
  const scroller = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [viewport, setViewport] = useState(0)
  const [zoom, setZoom] = useState(1)

  const isLoaded = timeline !== undefined
  useEffect(() => {
    if (!isLoaded || !scroller.current) return
    const observer = new ResizeObserver(([entry]) => setViewport(entry!.contentRect.width))
    observer.observe(scroller.current)
    return () => observer.disconnect()
  }, [isLoaded])

  const start = timeline?.start_ms ?? 0
  const length = timeline ? timeline.end_ms - timeline.start_ms : 1
  const smallest = viewport / length
  const mostZoom = Math.max(1, WIDEST_SECOND / 1000 / Math.max(smallest, 1e-6))
  // Pixels for each millisecond.
  const scale = smallest * Math.min(zoom, mostZoom)
  const place = (time: number) => (time - start) * scale

  // Drawing

  const draw = useCallback(() => {
    const painter = canvas.current?.getContext('2d')
    if (!painter || !timeline || !scroller.current || viewport === 0) return
    drawTrack(painter, {
      timeline,
      words,
      plan,
      clip: { start_ms: choices.start_ms, end_ms: choices.end_ms },
      width: viewport,
      scale,
      scrolled: scroller.current.scrollLeft,
    })
  }, [timeline, words, plan, choices.start_ms, choices.end_ms, viewport, scale])
  useEffect(draw, [draw])

  /** The place under the middle stays where it is while zooming. */
  const changeZoom = (next: number) => {
    const element = scroller.current
    const wanted = Math.min(mostZoom, Math.max(1, next))
    if (!element) return
    const middle = start + (element.scrollLeft + viewport / 2) / scale
    setZoom(wanted)
    requestAnimationFrame(() => {
      element.scrollLeft = (middle - start) * smallest * wanted - viewport / 2
      draw()
    })
  }

  /** Follow the line, but do not pull the timeline away from somebody who looks elsewhere. */
  const follow = useCallback((from: number, to: number) => {
    const element = scroller.current
    if (!element) return
    const isVisible = (x: number) =>
      x >= element.scrollLeft && x <= element.scrollLeft + element.clientWidth
    if (isVisible(from) && !isVisible(to)) element.scrollLeft = to - element.clientWidth * 0.15
  }, [])

  // Selecting with the pointer

  const from = useRef<{ time: number; x: number } | null>(null)
  const timeAt = (event: PointerEvent) => {
    const box = scroller.current!.getBoundingClientRect()
    const time = start + (event.clientX - box.left + scroller.current!.scrollLeft) / scale
    return Math.min(start + length, Math.max(start, time))
  }
  const borders = words.flatMap((word) => [word.start_ms, word.end_ms])
  const snap = (time: number) => {
    const border = nearest(borders, time)
    return Math.abs(border - time) * scale < SNAP_PIXELS ? border : time
  }

  const down = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || !timeline) return
    event.currentTarget.setPointerCapture?.(event.pointerId)
    from.current = { time: timeAt(event), x: event.clientX }
    select(null)
    preview.seek(from.current.time)
  }
  const drag = (event: PointerEvent) => {
    const begun = from.current
    if (!begun || Math.abs(event.clientX - begun.x) < CLICK_PIXELS) return
    const [a, b] = [snap(begun.time), snap(timeAt(event))].toSorted((x, y) => x - y)
    if (b! - a! >= PICTURE_MS) select({ start_ms: Math.round(a!), end_ms: Math.round(b!) })
  }

  if (!timeline) return <div className={cn('h-40 border-t bg-card', className)} />
  const outside = { left: place(choices.start_ms), right: place(choices.end_ms) }
  return (
    <section
      aria-label="Timeline"
      className={cn('flex flex-col gap-2 border-t bg-card px-4 py-3', className)}
    >
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <p className="flex-1 truncate tabular-nums">
          <NowAndHere clock={clock} />
          <span className="max-xl:hidden">
            {' '}
            Drag the two borders to trim, or press I and O. Drag over the waves to select.
          </span>
        </p>
        <Button
          size="sm"
          variant="ghost"
          disabled={timeline.start_ms === 0 && timeline.end_ms >= timeline.video_ms}
          onClick={showMore}
        >
          Show more around it
        </Button>
        <Button
          size="icon"
          variant="ghost"
          aria-label="Zoom out"
          disabled={zoom <= 1}
          onClick={() => changeZoom(zoom / ZOOM_STEP)}
        >
          <ZoomOutIcon />
        </Button>
        <Button
          size="icon"
          variant="ghost"
          aria-label="Zoom in"
          disabled={zoom >= mostZoom}
          onClick={() => changeZoom(zoom * ZOOM_STEP)}
        >
          <ZoomInIcon />
        </Button>
      </div>
      <div
        ref={scroller}
        onScroll={draw}
        className="relative overflow-x-auto overflow-y-hidden rounded-lg border bg-background"
      >
        <div
          className="relative h-24 touch-pan-x cursor-crosshair"
          style={{ width: length * scale }}
          onPointerDown={down}
          onPointerMove={drag}
          onPointerUp={() => (from.current = null)}
          onPointerCancel={() => (from.current = null)}
        >
          <canvas ref={canvas} aria-hidden className="sticky left-0 block h-full" />
          <div
            aria-hidden
            className="absolute inset-y-0 left-0 bg-background/70"
            style={{ width: outside.left }}
          />
          <div
            aria-hidden
            className="absolute inset-y-0 right-0 bg-background/70"
            style={{ left: outside.right }}
          />
          {plan.cuts.map((cut) => (
            <CutMark
              key={cut.key}
              cut={cut}
              left={place(cut.start_ms)}
              width={(cut.end_ms - cut.start_ms) * scale}
              isSelected={selection?.start_ms === cut.start_ms && selection.end_ms === cut.end_ms}
              onSelect={() => {
                select({ start_ms: cut.start_ms, end_ms: cut.end_ms })
                preview.seek(cut.start_ms)
              }}
            />
          ))}
          {selection && (
            <div
              aria-hidden
              className="pointer-events-none absolute inset-y-0 border-x-2 border-ring bg-primary/30"
              style={{
                left: place(selection.start_ms),
                width: (selection.end_ms - selection.start_ms) * scale,
              }}
            />
          )}
          <Border edge="start" words={words} timeline={timeline} scale={scale} timeAt={timeAt} />
          <Border edge="end" words={words} timeline={timeline} scale={scale} timeAt={timeAt} />
          <Playhead clock={clock} start={start} scale={scale} onMove={follow} />
        </div>
      </div>
    </section>
  )
}

function NowAndHere({ clock }: { clock: Clock }) {
  const { plan } = useEditor()
  const label = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    const show = () => {
      const time = clock.get()
      const inClip = toClipTime(plan.pieces, time)
      if (label.current) {
        label.current.textContent =
          `${formatMoment(time)} in the video` +
          (inClip === null ? ', not in the clip.' : `, ${formatMoment(inClip)} in the clip.`)
      }
    }
    show()
    return clock.subscribe(show)
  }, [clock, plan])
  return <span ref={label} />
}

/** Moves with every picture, so it changes the page directly and not through React. */
function Playhead({
  clock,
  start,
  scale,
  onMove,
}: {
  clock: Clock
  start: number
  scale: number
  onMove: (from: number, to: number) => void
}) {
  const line = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let last = -1
    const show = () => {
      const x = (clock.get() - start) * scale
      if (line.current) line.current.style.transform = `translateX(${x}px)`
      if (last >= 0) onMove(last, x)
      last = x
    }
    show()
    return clock.subscribe(show)
  }, [clock, start, scale, onMove])
  return (
    <div
      ref={line}
      aria-hidden
      className="pointer-events-none absolute inset-y-0 left-0 z-20 w-0.5 -translate-x-1/2 bg-foreground"
    />
  )
}

function CutMark({
  cut,
  left,
  width,
  isSelected,
  onSelect,
}: {
  cut: Cut
  left: number
  width: number
  isSelected: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      title={describeCut(cut)}
      aria-label={`${describeCut(cut)}, ${cut.is_on ? 'cut out' : 'stays'}`}
      aria-pressed={isSelected}
      // The track below would start a new selection.
      onPointerDown={(event) => event.stopPropagation()}
      onClick={onSelect}
      style={{ left, width: Math.max(4, width) }}
      className={cn(
        'absolute top-4 bottom-7 cursor-pointer rounded-sm border',
        cut.is_on
          ? 'border-destructive/60 bg-destructive/25 hover:bg-destructive/40'
          : 'border-dashed border-muted-foreground/60 hover:bg-muted/60',
      )}
    />
  )
}

/** The first or the last moment of the clip. It snaps to the gaps between words. */
function Border({
  edge,
  words,
  timeline,
  scale,
  timeAt,
}: {
  edge: 'start' | 'end'
  words: TimelineWord[]
  timeline: Timeline
  scale: number
  timeAt: (event: PointerEvent) => number
}) {
  const { choices, trim } = useEditor()
  const time = edge === 'start' ? choices.start_ms : choices.end_ms
  const span: Span = timeline
  const points = edge === 'start' ? startPoints(words, span) : endPoints(words, span)
  const dragging = useRef(0)
  const [isDragging, setIsDragging] = useState(false)

  const move = (event: PointerEvent) => {
    if (!isDragging) return
    const wanted = timeAt(event)
    // Alt gives every single moment, for places without words.
    trim(edge, event.altKey ? wanted : nearest(points, wanted), `trim-${dragging.current}`)
  }
  const press = (event: KeyboardEvent) => {
    const direction = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : null
    if (direction === null) return
    event.preventDefault()
    event.stopPropagation()
    trim(edge, event.shiftKey ? time + direction * PICTURE_MS : neighbour(points, time, direction))
  }
  return (
    <div
      // An <input> cannot be a handle that you drag over the waves.
      // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
      role="slider"
      tabIndex={0}
      aria-label={edge === 'start' ? 'Start of the clip' : 'End of the clip'}
      aria-valuemin={timeline.start_ms}
      aria-valuemax={timeline.end_ms}
      aria-valuenow={time}
      aria-valuetext={formatMoment(time)}
      onPointerDown={(event) => {
        event.stopPropagation()
        event.currentTarget.setPointerCapture?.(event.pointerId)
        dragging.current += 1
        setIsDragging(true)
      }}
      onPointerMove={move}
      onPointerUp={() => setIsDragging(false)}
      onPointerCancel={() => setIsDragging(false)}
      onKeyDown={press}
      style={{ left: (time - timeline.start_ms) * scale }}
      className={cn(
        'absolute inset-y-0 z-10 flex w-3 cursor-ew-resize touch-none items-center justify-center bg-primary hover:bg-primary-hover',
        edge === 'start' ? '-translate-x-full rounded-l-md' : 'rounded-r-md',
      )}
    >
      <span aria-hidden className="h-5 w-0.5 rounded-full bg-primary-foreground/80" />
    </div>
  )
}
