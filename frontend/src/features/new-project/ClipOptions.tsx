import type { HighlightRequest } from '@/api/highlights'
import { CheckOption } from '@/components/CheckOption'
import { SegmentedControl } from '@/components/SegmentedControl'

type Length = 'short' | 'medium' | 'long' | 'any'

const LENGTHS: { value: Length; label: string; seconds: [number, number] }[] = [
  { value: 'short', label: '10 to 30 s', seconds: [10, 30] },
  { value: 'medium', label: '20 to 60 s', seconds: [20, 60] },
  { value: 'long', label: '30 to 90 s', seconds: [30, 90] },
  { value: 'any', label: '15 to 90 s', seconds: [15, 90] },
]

export const DEFAULT_CLIPS: HighlightRequest = {
  min_seconds: 20,
  max_seconds: 60,
  wanted: 10,
  topic: '',
}

/** Whether ClipForge should go on with the search for clips, and how long they may be. */
export function ClipOptions({
  value,
  onChange,
}: {
  value: HighlightRequest | null
  onChange: (value: HighlightRequest | null) => void
}) {
  const chosen = LENGTHS.find(({ seconds }) => seconds[0] === value?.min_seconds)?.value ?? 'any'
  return (
    <div className="space-y-4">
      <CheckOption
        label="Look for clips as soon as the transcript is ready"
        text="You can also do this later, and as often as you like."
        isOn={value !== null}
        onChange={(isOn) => onChange(isOn ? DEFAULT_CLIPS : null)}
      />
      {value && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <span aria-hidden>Length of the clips</span>
          <SegmentedControl
            label="Length of the clips"
            options={LENGTHS}
            value={chosen}
            onChange={(length) => {
              const [min_seconds, max_seconds] = LENGTHS.find(
                ({ value: name }) => name === length,
              )!.seconds
              onChange({ ...value, min_seconds, max_seconds })
            }}
          />
        </div>
      )}
    </div>
  )
}
