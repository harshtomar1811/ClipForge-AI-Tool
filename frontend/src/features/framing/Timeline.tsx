import type { Crop } from '@/api/framing'
import { colourOf } from '@/features/framing/drawing'
import { LAYOUT_NAMES } from '@/features/framing/layouts'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

/** The whole clip from left to right. Every part is a button, coloured by who is shown. */
export function Timeline({
  crop,
  time,
  selected,
  onSelect,
}: {
  crop: Crop
  time: number
  selected: string | undefined
  onSelect: (partId: string) => void
}) {
  const length = crop.end_ms - crop.start_ms
  const place = (at: number) => `${((at - crop.start_ms) / length) * 100}%`
  return (
    <div className="space-y-1.5">
      <div className="relative h-11">
        {crop.parts.map((part, index) => {
          const colours = part.people.map(colourOf)
          const names = part.people.map((person) => crop.people[person]?.name).join(' and ')
          return (
            <button
              key={part.id}
              type="button"
              aria-pressed={part.id === selected}
              aria-label={`Part ${index + 1}, ${formatDuration(part.start_ms - crop.start_ms)} to ${formatDuration(part.end_ms - crop.start_ms)}: ${names || LAYOUT_NAMES[part.layout]}${part.needs_check ? ', please check' : ''}`}
              onClick={() => onSelect(part.id)}
              style={{
                left: place(part.start_ms),
                width: `calc(${((part.end_ms - part.start_ms) / length) * 100}% - 2px)`,
                background:
                  colours.length > 0
                    ? `linear-gradient(${colours.map((c, i) => `${c} ${(i / colours.length) * 100}% ${((i + 1) / colours.length) * 100}%`).join(', ')})`
                    : undefined,
              }}
              className={cn(
                'absolute inset-y-1.5 min-w-1 cursor-pointer rounded-sm bg-muted-foreground/50 opacity-60 transition-opacity hover:opacity-100',
                part.id === selected && 'inset-y-0 opacity-100 ring-2 ring-foreground',
                part.needs_check &&
                  'after:absolute after:-top-1 after:-right-1 after:size-3 after:rounded-full after:border-2 after:border-card after:bg-warning',
              )}
            />
          )
        })}
        <span
          aria-hidden
          style={{ left: place(Math.min(Math.max(time, crop.start_ms), crop.end_ms)) }}
          className="pointer-events-none absolute inset-y-0 w-0.5 -translate-x-1/2 bg-foreground"
        />
      </div>
      <div aria-hidden className="relative h-2">
        {crop.shots.slice(1).map((shot) => (
          <span
            key={shot.start_ms}
            title="Camera cut"
            style={{ left: place(shot.start_ms) }}
            className="absolute size-2 -translate-x-1/2 rotate-45 bg-muted-foreground"
          />
        ))}
      </div>
    </div>
  )
}
