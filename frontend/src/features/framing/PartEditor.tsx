import { CheckIcon, RotateCcwIcon, ScissorsIcon, TriangleAlertIcon, XIcon } from 'lucide-react'
import { useState } from 'react'

import type { Crop, Part, PartAction } from '@/api/framing'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { colourOf } from '@/features/framing/drawing'
import { windowAt } from '@/features/framing/geometry'
import { filled } from '@/lib/filled'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

/** The smallest piece that may stay on each side of a new cut. */
const SHORTEST_PART_MS = 200

type PartEditorProps = {
  crop: Crop
  part: Part
  number: number
  time: number
  isBusy: boolean
  onChange: (change: PartAction) => void
  /** Shows a layout without saving it. */
  onTry: (part: Part | null) => void
}

/** Who or what is shown in one part. Your choice stays when ClipForge searches again. */
export function PartEditor({ crop, part, number, time, isBusy, onChange, onTry }: PartEditorProps) {
  const choose = (layout: Part['layout'], people: number[] = []) =>
    onChange({ action: 'layout', part_id: part.id, layout, people })
  const isFollowing = (person: number) =>
    part.layout === 'single' && part.people.length === 1 && part.people[0] === person
  const canCut = time >= part.start_ms + SHORTEST_PART_MS && time <= part.end_ms - SHORTEST_PART_MS
  const pair = part.layout === 'split' ? part.people : part.visible.slice(0, 2)

  return (
    <section aria-label={`Part ${number}`} className="space-y-5 rounded-xl border bg-card p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="font-semibold">
            Part {number} of {crop.parts.length}
          </h2>
          <p className="text-sm text-muted-foreground tabular-nums">
            {formatDuration(part.start_ms - crop.start_ms)} to{' '}
            {formatDuration(part.end_ms - crop.start_ms)}. {part.explanation}.
          </p>
        </div>
        {part.needs_check ? (
          <Badge variant="warning">
            <TriangleAlertIcon />
            Please check
          </Badge>
        ) : part.is_checked ? (
          <Badge variant="success">
            <CheckIcon />
            {part.is_manual ? 'Your choice' : 'Checked'}
          </Badge>
        ) : (
          <Badge>{part.is_manual ? 'Your cut' : 'Automatic'}</Badge>
        )}
      </div>

      <fieldset disabled={isBusy} className="space-y-3">
        <legend className="mb-2 text-sm font-medium">What should be in the picture?</legend>
        <div className="flex flex-wrap gap-2">
          {part.visible.map((person) => (
            <Choice
              key={person}
              isActive={isFollowing(person)}
              onChoose={() => choose('single', [person])}
            >
              <span
                aria-hidden
                className="size-2.5 rounded-full"
                style={{ background: colourOf(person) }}
              />
              {crop.people[person]?.name}
            </Choice>
          ))}
          {part.visible.length >= 2 && (
            <Choice isActive={part.layout === 'split'} onChoose={() => choose('split', pair)}>
              Split screen
            </Choice>
          )}
          <Choice isActive={part.layout === 'fit'} onChoose={() => choose('fit')}>
            Whole picture
          </Choice>
          <Choice
            isActive={part.layout === 'centre'}
            onChoose={() => {
              const { x, y } = middleOf(part, time)
              onChange({ action: 'layout', part_id: part.id, layout: 'centre', people: [], x, y })
            }}
          >
            Fixed place
          </Choice>
        </div>
        {part.layout === 'split' && part.visible.length > 2 && (
          <SplitPeople
            key={part.id}
            crop={crop}
            part={part}
            onChoose={(people) => choose('split', people)}
          />
        )}
        {part.layout === 'centre' && (
          <PlaceSlider key={part.id} crop={crop} part={part} onChange={onChange} onTry={onTry} />
        )}
      </fieldset>

      <div className="flex flex-wrap gap-2 border-t pt-4">
        <Button
          size="sm"
          variant={part.is_checked ? 'outline' : 'default'}
          disabled={isBusy}
          onClick={() =>
            onChange({ action: 'check', part_id: part.id, is_checked: !part.is_checked })
          }
        >
          {part.is_checked ? <XIcon /> : <CheckIcon />}
          {part.is_checked ? 'Not right' : 'Looks right'}
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={isBusy || !canCut}
          onClick={() => onChange({ action: 'cut', part_id: part.id, time_ms: Math.round(time) })}
        >
          <ScissorsIcon />
          Cut here
        </Button>
        {(part.is_manual || part.is_checked) && (
          <Button
            size="sm"
            variant="ghost"
            disabled={isBusy}
            onClick={() => onChange({ action: 'reset', part_id: part.id })}
          >
            <RotateCcwIcon />
            Back to automatic
          </Button>
        )}
      </div>
    </section>
  )
}

function Choice({
  isActive,
  onChoose,
  children,
}: {
  isActive: boolean
  onChoose: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      aria-pressed={isActive}
      onClick={() => !isActive && onChoose()}
      className={cn(
        'inline-flex h-9 cursor-pointer items-center gap-2 rounded-md border border-input px-3 text-sm transition-colors hover:bg-muted disabled:pointer-events-none disabled:opacity-50',
        isActive && 'border-ring bg-accent text-accent-foreground hover:bg-accent',
      )}
    >
      {children}
    </button>
  )
}

function SplitPeople({
  crop,
  part,
  onChoose,
}: {
  crop: Crop
  part: Part
  onChoose: (people: number[]) => void
}) {
  const [top = 0, bottom = 0] = part.people
  const options = part.visible.map((person) => (
    <option key={person} value={person}>
      {crop.people[person]?.name}
    </option>
  ))
  // The same person cannot be in both halves, so they change places.
  return (
    <div className="grid max-w-md gap-3 sm:grid-cols-2">
      <label className="space-y-1.5 text-sm">
        Above
        <Select
          value={top}
          onChange={(event) => {
            const person = Number(event.target.value)
            onChoose([person, person === bottom ? top : bottom])
          }}
        >
          {options}
        </Select>
      </label>
      <label className="space-y-1.5 text-sm">
        Below
        <Select
          value={bottom}
          onChange={(event) => {
            const person = Number(event.target.value)
            onChoose([person === top ? bottom : top, person])
          }}
        >
          {options}
        </Select>
      </label>
    </div>
  )
}

/** The middle of what the part shows now. A fixed window starts there. */
function middleOf(part: Part, time: number) {
  const window = part.windows[0]
  if (!window) return { x: 0.5, y: 0.5 }
  const { x, y } = windowAt(window, time)
  return { x: clamp(x + window.width / 2), y: clamp(y + window.height / 2) }
}

const clamp = (value: number) => Math.min(1, Math.max(0, value))

function PlaceSlider({
  crop,
  part,
  onChange,
  onTry,
}: {
  crop: Crop
  part: Part
  onChange: (change: PartAction) => void
  onTry: (part: Part | null) => void
}) {
  const window = part.windows[0]!
  const isWide = crop.width / crop.height > 9 / 16
  const size = isWide ? window.width : window.height
  const start = part.start_ms
  const corner = window.points[0]!
  const [place, setPlace] = useState(isWide ? corner.x : corner.y)
  if (size >= 1) return null

  const at = (value: number): Part => ({
    ...part,
    windows: [
      {
        ...window,
        points: [{ time_ms: start, x: isWide ? value : corner.x, y: isWide ? corner.y : value }],
      },
    ],
  })
  const save = () => {
    const middle = clamp(place + size / 2)
    onChange({
      action: 'layout',
      part_id: part.id,
      layout: 'centre',
      people: [],
      x: isWide ? middle : 0.5,
      y: isWide ? 0.5 : middle,
    })
  }
  return (
    <label className="block max-w-md space-y-2 text-sm">
      {isWide ? 'From left to right' : 'From top to bottom'}
      <input
        type="range"
        min={0}
        max={1 - size}
        step={0.005}
        value={place}
        style={filled(place, 0, 1 - size)}
        onChange={(event) => {
          const value = Number(event.target.value)
          setPlace(value)
          onTry(at(value))
        }}
        // Saved when you let go, not at every step.
        onPointerUp={save}
        onKeyUp={save}
        className="w-full cursor-pointer"
      />
    </label>
  )
}
