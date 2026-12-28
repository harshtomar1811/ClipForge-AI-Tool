import { LoaderCircleIcon } from 'lucide-react'
import { useState } from 'react'

import { usePicture, type Choices } from '@/api/exports'
import { ErrorNotice } from '@/components/ErrorNotice'
import { formatDuration } from '@/lib/format'
import { useSettled } from '@/lib/useSettled'
import { cn } from '@/lib/utils'

/** A picture that FFmpeg draws exactly as in the finished clip, at any moment of it. */
export function ExactPicture({
  clipId,
  choices,
  lengthMs,
}: {
  clipId: string
  choices: Choices
  lengthMs: number
}) {
  // A second in, the headline and the first words are visible.
  const [wanted, setWanted] = useState(1_000)
  const time = Math.min(wanted, Math.max(0, lengthMs - 40))
  const picture = usePicture(clipId, choices, useSettled(time, 250))
  return (
    <section
      aria-label="Exact picture"
      className="space-y-3 max-lg:mx-auto max-lg:w-full max-lg:max-w-72 lg:sticky lg:top-6"
    >
      <div className="relative aspect-9/16 overflow-hidden rounded-xl border bg-black">
        {picture.data && (
          <img
            src={picture.data}
            alt={`The finished clip at ${formatDuration(time)}`}
            className={cn('size-full transition-opacity', picture.isFetching && 'opacity-60')}
          />
        )}
        {picture.isFetching && (
          <LoaderCircleIcon
            aria-label="Drawing the picture"
            className="absolute top-1/2 left-1/2 size-8 -translate-1/2 animate-spin"
          />
        )}
      </div>
      <div className="flex items-center gap-3">
        <input
          type="range"
          aria-label="Moment in the finished clip"
          aria-valuetext={formatDuration(time)}
          min={0}
          max={Math.max(1, lengthMs)}
          step={40}
          value={time}
          onChange={(event) => setWanted(event.target.valueAsNumber)}
          className="min-w-0 flex-1 cursor-pointer accent-primary-text"
        />
        <span className="text-sm text-muted-foreground tabular-nums">
          {formatDuration(time)} / {formatDuration(lengthMs)}
        </span>
      </div>
      <p className="text-xs text-muted-foreground">
        One picture, drawn exactly as in the finished clip.
      </p>
      {picture.error && <ErrorNotice error={picture.error} />}
    </section>
  )
}
