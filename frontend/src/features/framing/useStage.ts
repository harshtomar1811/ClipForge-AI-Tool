import { useCallback, useEffect, useRef, useState } from 'react'

import type { Crop, Part } from '@/api/framing'
import { drawOverlay, drawVertical } from '@/features/framing/drawing'
import { partAt } from '@/features/framing/geometry'

/**
 * Plays one clip and draws both pictures: the boxes over the video, and the vertical
 * picture beside it. Drawing happens once for every picture of the video, outside of React.
 */
export function useStage(crop: Crop) {
  const video = useRef<HTMLVideoElement>(null)
  const overlay = useRef<HTMLCanvasElement>(null)
  const vertical = useRef<HTMLCanvasElement>(null)
  const [time, setTime] = useState(crop.start_ms)
  const [isPlaying, setIsPlaying] = useState(false)
  // A layout that is being tried out, before it is saved.
  const [draft, setDraft] = useState<Part | null>(null)

  const draw = useCallback(
    (now: number) => {
      const parts = draft
        ? crop.parts.map((part) => (part.id === draft.id ? draft : part))
        : crop.parts
      const part = partAt(parts, now)
      const ratio = window.devicePixelRatio || 1
      for (const canvas of [overlay.current, vertical.current]) {
        if (!canvas) continue
        const width = Math.round(canvas.clientWidth * ratio)
        const height = Math.round(canvas.clientHeight * ratio)
        // Setting the size clears the canvas, so only do it when needed.
        if (canvas.width !== width) canvas.width = width
        if (canvas.height !== height) canvas.height = height
      }
      const over = overlay.current?.getContext('2d')
      if (over) drawOverlay(over, over.canvas, crop, part, now, ratio)
      const beside = vertical.current?.getContext('2d')
      if (beside && video.current) drawVertical(beside, beside.canvas, video.current, part, now)
    },
    [crop, draft],
  )

  useEffect(() => {
    const element = video.current
    if (!element) return
    let handle = 0
    const hasFrames = 'requestVideoFrameCallback' in element
    const show = (now: number) => {
      draw(now)
      setTime(now)
      if (now >= crop.end_ms && !element.paused) element.pause()
    }
    // The browser says exactly which picture is on the screen. `currentTime` can already
    // be one picture ahead, and at a cut that would be visible.
    const next = () => {
      if (hasFrames) {
        handle = element.requestVideoFrameCallback((_, picture) => {
          show(picture.mediaTime * 1000)
          next()
        })
      }
    }
    next()
    const update = () => {
      if (!hasFrames || element.paused) show(element.currentTime * 1000)
    }
    const redraw = () => draw(element.currentTime * 1000)
    const observer = new ResizeObserver(redraw)
    observer.observe(element)
    const listeners = [
      ['timeupdate', update],
      ['seeked', update],
      ['loadeddata', redraw],
    ] as const
    for (const [name, listener] of listeners) element.addEventListener(name, listener)
    redraw()
    return () => {
      if (hasFrames) element.cancelVideoFrameCallback(handle)
      observer.disconnect()
      for (const [name, listener] of listeners) element.removeEventListener(name, listener)
    }
  }, [crop.end_ms, draw])

  const jump = useCallback((to: number) => {
    if (video.current) video.current.currentTime = to / 1000
    setTime(to)
  }, [])

  const toggle = useCallback(() => {
    const element = video.current
    if (!element) return
    if (!element.paused) {
      element.pause()
      return
    }
    const now = element.currentTime * 1000
    if (now < crop.start_ms || now >= crop.end_ms - 50) element.currentTime = crop.start_ms / 1000
    void element.play()
  }, [crop.start_ms, crop.end_ms])

  return {
    video,
    overlay,
    vertical,
    time,
    jump,
    toggle,
    isPlaying,
    setIsPlaying,
    draft,
    setDraft,
  }
}
