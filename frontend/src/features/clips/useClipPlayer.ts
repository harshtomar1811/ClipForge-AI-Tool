import { useCallback, useEffect, useRef, useState } from 'react'

export type Span = { id: string; start_ms: number; end_ms: number }

/** Plays one part of the video and stops at its end. */
export function useClipPlayer() {
  const player = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState<Span | null>(null)

  const play = useCallback((clip: Span) => {
    const video = player.current
    if (!video) return
    video.currentTime = clip.start_ms / 1000
    setPlaying(clip)
    void video.play()
  }, [])

  const stop = useCallback(() => {
    player.current?.pause()
    setPlaying(null)
  }, [])

  useEffect(() => {
    const video = player.current
    if (!video || !playing) return
    let frame = 0
    const check = () => {
      const time = video.currentTime * 1000
      // Whoever moves the slider to another place wants to see that place.
      if (time < playing.start_ms - 1_000 || time > playing.end_ms + 1_000) setPlaying(null)
      else if (time >= playing.end_ms) stop()
      else frame = requestAnimationFrame(check)
    }
    frame = requestAnimationFrame(check)
    return () => cancelAnimationFrame(frame)
  }, [playing, stop])

  return { player, playing: playing?.id ?? null, play, stop }
}
