import { useCallback, useEffect, useRef, useState } from 'react'

import type { Segment } from '@/api/transcripts'

/** The last item that has started at this moment, or -1. Works on sorted lists. */
export function findCurrent(items: { start_ms: number }[], time: number) {
  let low = 0
  let high = items.length - 1
  while (low <= high) {
    const middle = (low + high) >> 1
    if (items[middle]!.start_ms <= time) low = middle + 1
    else high = middle - 1
  }
  return high
}

/**
 * Connects the player with the text: which sentence and word are spoken now, and
 * jumping to a moment. Only a change of the word updates the page, not every frame.
 */
export function usePlayback(segments: Segment[]) {
  const player = useRef<HTMLVideoElement>(null)
  const [current, setCurrent] = useState({ segment: -1, word: -1 })

  const update = useCallback(() => {
    const time = (player.current?.currentTime ?? 0) * 1000
    const segment = findCurrent(segments, time)
    const word = segment < 0 ? -1 : findCurrent(segments[segment]!.words, time)
    setCurrent((old) => (old.segment === segment && old.word === word ? old : { segment, word }))
  }, [segments])

  useEffect(() => {
    let frame = 0
    const video = player.current
    if (!video) return
    const follow = () => {
      update()
      if (!video.paused) frame = requestAnimationFrame(follow)
    }
    const start = () => {
      cancelAnimationFrame(frame)
      follow()
    }
    video.addEventListener('play', start)
    video.addEventListener('seeked', start)
    return () => {
      cancelAnimationFrame(frame)
      video.removeEventListener('play', start)
      video.removeEventListener('seeked', start)
    }
  }, [update])

  const playFrom = useCallback((milliseconds: number) => {
    const video = player.current
    if (!video) return
    video.currentTime = milliseconds / 1000
    void video.play()
  }, [])

  return { player, current, playFrom }
}
