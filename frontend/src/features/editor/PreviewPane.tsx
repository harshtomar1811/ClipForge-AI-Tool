import {
  LoaderCircleIcon,
  PauseIcon,
  PlayIcon,
  ScanEyeIcon,
  Volume2Icon,
  VolumeXIcon,
} from 'lucide-react'
import { useState } from 'react'

import { usePicture } from '@/api/exports'
import { mediaUrl } from '@/api/projects'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { useClock } from '@/features/editor/clock'
import { useEditor } from '@/features/editor/editorContext'
import { nearClipTime, toClipTime, toVideoTime } from '@/features/editor/time'
import { filled } from '@/lib/filled'
import { formatDuration } from '@/lib/format'
import { useSettled } from '@/lib/useSettled'
import { cn } from '@/lib/utils'

/** The clip as it will look, with a player. */
export function PreviewPane({ className }: { className?: string }) {
  const { edit, choices, plan, clock, preview } = useEditor()
  const [isMuted, setIsMuted] = useState(false)
  const [wantsExact, setWantsExact] = useState(false)
  // Ten steps a second are enough for a slider.
  const time = useClock(clock, (now) => Math.round(nearClipTime(plan.pieces, now) / 100) * 100)
  const isCutOut = useClock(clock, (now) => toClipTime(plan.pieces, now) === null)
  const isExact = wantsExact && !preview.isPlaying
  const picture = usePicture(
    edit.id,
    useSettled(choices, 300),
    useSettled(Math.min(time, plan.length_ms - 40), 200),
    isExact,
  )
  const source = edit.preview_id ? mediaUrl(edit.preview_id) : undefined

  return (
    <section
      aria-label="Preview"
      className={cn('flex min-h-0 flex-col items-center gap-3', className)}
    >
      {/* On a wide screen: everything that header, controls and timeline leave free. */}
      <div className="relative aspect-9/16 w-full shrink-0 overflow-hidden rounded-xl border bg-screen lg:h-[calc(max(100dvh,40rem)-21.5rem)] max-lg:max-w-80 lg:w-auto">
        {/* Two players for one file: see ClipPlayer. Only the canvas is visible. */}
        {[preview.first, preview.second].map((player, index) => (
          <video
            key={index}
            ref={player}
            src={source && `${source}#t=${choices.start_ms / 1000}`}
            preload="auto"
            playsInline
            aria-hidden
            tabIndex={-1}
            className="pointer-events-none absolute inset-0 size-full opacity-0"
          >
            <track kind="captions" />
          </video>
        ))}
        <canvas
          ref={preview.canvas}
          onClick={preview.toggle}
          className="absolute inset-0 size-full cursor-pointer"
        >
          Preview of the vertical clip
        </canvas>
        {isExact && picture.data && (
          <img
            src={picture.data}
            alt={`The finished clip at ${formatDuration(time)}`}
            className={cn(
              'pointer-events-none absolute inset-0 size-full transition-opacity',
              picture.isFetching && 'opacity-60',
            )}
          />
        )}
        {isExact && picture.isFetching && (
          <LoaderCircleIcon
            aria-label="Drawing the picture"
            className="absolute top-1/2 left-1/2 size-8 -translate-1/2 animate-spin"
          />
        )}
        {isCutOut && !preview.isPlaying && (
          <span className="absolute top-3 left-1/2 -translate-x-1/2 rounded-full bg-background/80 px-3 py-1 text-xs whitespace-nowrap">
            Not in the clip
          </span>
        )}
      </div>
      <div className="w-full space-y-2">
        <input
          type="range"
          aria-label="Position in the clip"
          aria-valuetext={formatDuration(time)}
          min={0}
          max={Math.max(1, plan.length_ms)}
          step={100}
          value={Math.min(time, plan.length_ms)}
          style={filled(time, 0, plan.length_ms)}
          onChange={(event) => preview.seek(toVideoTime(plan.pieces, event.target.valueAsNumber))}
          className="block w-full cursor-pointer"
        />
        <div className="flex items-center gap-1">
          <Button
            size="icon"
            aria-label={preview.isPlaying ? 'Pause' : 'Play'}
            onClick={preview.toggle}
          >
            {preview.isPlaying ? <PauseIcon /> : <PlayIcon />}
          </Button>
          <Button
            size="icon"
            variant="ghost"
            aria-label="Sound off"
            aria-pressed={isMuted}
            onClick={() => {
              preview.mute(!isMuted)
              setIsMuted(!isMuted)
            }}
          >
            {isMuted ? <VolumeXIcon /> : <Volume2Icon />}
          </Button>
          <span className="flex-1 text-center text-xs text-muted-foreground tabular-nums">
            {formatDuration(time)} / {formatDuration(plan.length_ms)}
          </span>
          <Button
            size="icon"
            variant={isExact ? 'default' : 'ghost'}
            title="Exact picture: drawn by FFmpeg, as in the finished clip"
            aria-label="Exact picture"
            aria-pressed={isExact}
            onClick={() => {
              preview.pause()
              setWantsExact(!isExact)
            }}
          >
            <ScanEyeIcon />
          </Button>
        </div>
        {isExact && picture.error && <ErrorNotice error={picture.error} />}
      </div>
    </section>
  )
}
