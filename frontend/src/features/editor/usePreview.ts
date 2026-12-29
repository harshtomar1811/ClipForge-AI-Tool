import { useCallback, useEffect, useRef, useState } from 'react'

import type { FontInfo } from '@/api/editor'
import type { Plan } from '@/api/exports'
import { ClipPlayer } from '@/features/editor/ClipPlayer'
import type { Clock } from '@/features/editor/clock'
import {
  drawCaptions,
  drawHeadline,
  fontFamily,
  zoomAt,
  type Fonts,
} from '@/features/editor/drawing'
import { toClipTime } from '@/features/editor/time'
import { drawVertical } from '@/features/framing/drawing'
import { partAt } from '@/features/framing/geometry'

/** Loads the fonts that the exports use. Until then, captions are not drawn at all. */
export function useFonts(list: FontInfo[] | undefined): Fonts {
  const [fonts, setFonts] = useState<Fonts>(new Map())
  useEffect(() => {
    if (!list || typeof FontFace === 'undefined') return
    let isCurrent = true
    for (const font of list) {
      void new FontFace(fontFamily(font.name), `url(${font.address})`)
        .load()
        .then((face) => {
          document.fonts.add(face)
          if (isCurrent) setFonts((old) => new Map(old).set(font.name, font))
        })
        .catch(() => {})
    }
    return () => {
      isCurrent = false
    }
  }, [list])
  return fonts
}

/**
 * Connects the player, the canvas and the clock.
 *
 * Every picture of the video goes the same way: the player shows it, `draw` cuts the
 * vertical window out of it and writes the captions on top, and the clock tells the rest of
 * the page where we are.
 */
export function usePreview(plan: Plan, fonts: Fonts, clock: Clock) {
  const first = useRef<HTMLVideoElement>(null)
  const second = useRef<HTMLVideoElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const player = useRef<ClipPlayer | null>(null)
  const [isPlaying, setIsPlaying] = useState(false)
  // The player lives longer than one plan, so it always asks for the newest one.
  const newest = useRef({ plan, fonts })

  const draw = useCallback(
    (video: HTMLVideoElement, time: number) => {
      const element = canvas.current
      const painter = element?.getContext('2d')
      if (element && painter) {
        const ratio = window.devicePixelRatio || 1
        const width = Math.round(element.clientWidth * ratio)
        const height = Math.round(element.clientHeight * ratio)
        // Setting the size clears the canvas, so only do it when needed.
        if (element.width !== width) element.width = width
        if (element.height !== height) element.height = height
        const { plan, fonts } = newest.current
        const part = partAt(plan.parts, time)
        drawVertical(painter, element, video, part, time, zoomAt(plan, part, time))
        const clipTime = toClipTime(plan.pieces, time)
        if (clipTime !== null && video.videoWidth > 0) {
          drawCaptions(painter, element, plan, fonts, clipTime)
          drawHeadline(painter, element, plan.headline, fonts, clipTime)
        }
      }
      clock.set(time)
    },
    [clock],
  )

  useEffect(() => {
    if (!first.current || !second.current) return
    const made = new ClipPlayer([first.current, second.current], {
      onPicture: draw,
      onPlaying: setIsPlaying,
    })
    player.current = made
    made.setPieces(newest.current.plan.pieces)
    const observer = new ResizeObserver(() => made.redraw())
    if (canvas.current) observer.observe(canvas.current)
    return () => {
      observer.disconnect()
      made.destroy()
      player.current = null
    }
  }, [draw])

  useEffect(() => {
    newest.current = { plan, fonts }
    player.current?.setPieces(plan.pieces)
    player.current?.redraw()
  }, [plan, fonts])

  const seek = useCallback(
    (time: number) => {
      player.current?.seek(time)
      clock.set(time)
    },
    [clock],
  )
  const toggle = useCallback(() => {
    if (player.current?.isPlaying) player.current.pause()
    else void player.current?.play()
  }, [])
  const pause = useCallback(() => player.current?.pause(), [])
  const mute = useCallback((isMuted: boolean) => player.current?.setMuted(isMuted), [])

  return { first, second, canvas, isPlaying, seek, toggle, pause, mute }
}

export type Preview = ReturnType<typeof usePreview>
