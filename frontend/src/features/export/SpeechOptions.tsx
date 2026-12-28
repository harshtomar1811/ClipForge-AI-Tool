import type { Choices, ClipEdit, Cut, Plan } from '@/api/exports'
import { CheckOption } from '@/components/CheckOption'
import { Card, CardTitle } from '@/components/ui/card'
import { formatDuration } from '@/lib/format'

/** What is cut out between the words, with a switch for every single piece. */
export function SpeechOptions({
  edit,
  plan,
  choices,
  onChange,
}: {
  edit: ClipEdit
  plan: Plan
  choices: Choices
  onChange: (changes: Partial<Choices>) => void
}) {
  const saved = plan.original_ms - plan.length_ms
  const removed = plan.cuts.filter((cut) => cut.is_on).length
  const toggle = (key: string) =>
    onChange({
      switched: choices.switched.includes(key)
        ? choices.switched.filter((other) => other !== key)
        : [...choices.switched, key],
    })
  return (
    <Card aria-label="Speech" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <CardTitle>Speech</CardTitle>
        <p className="text-sm text-muted-foreground tabular-nums">
          {saved >= 100
            ? `${(saved / 1000).toFixed(1)} seconds shorter`
            : 'Nothing is cut out of this clip'}
        </p>
      </div>
      <CheckOption
        label="Shorten long pauses"
        text="A short breath always stays. Laughter and music are never cut."
        isOn={choices.shorten_silences}
        onChange={(isOn) => onChange({ shorten_silences: isOn })}
      />
      <CheckOption
        label="Remove “um” and “uh”"
        text="Only where nobody will hear the cut."
        isOn={choices.remove_fillers}
        onChange={(isOn) => onChange({ remove_fillers: isOn })}
      />
      {plan.cuts.length > 0 && (
        <details className="rounded-lg border border-input text-sm">
          <summary className="cursor-pointer rounded-lg px-4 py-2.5 font-medium">
            Decide piece by piece: {removed} of {plan.cuts.length} cut out
          </summary>
          <ul className="max-h-72 space-y-3 overflow-y-auto border-t border-input p-4">
            {plan.cuts.map((cut) => (
              <li key={cut.key}>
                <CheckOption
                  label={
                    <>
                      <span className="mr-2 text-muted-foreground tabular-nums">
                        {formatDuration(cut.start_ms - edit.start_ms)}
                      </span>
                      {describe(cut)}
                    </>
                  }
                  text={explain(cut)}
                  isOn={cut.is_on}
                  onChange={() => toggle(cut.key)}
                />
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  )
}

function describe(cut: Cut) {
  const seconds = `${((cut.end_ms - cut.start_ms) / 1000).toFixed(1)} s`
  switch (cut.kind) {
    case 'silence':
      return `Pause, ${seconds}`
    case 'unclear':
      return `Speech without words, ${seconds}`
    default:
      return `“${cut.text}”, ${seconds}`
  }
}

function explain(cut: Cut) {
  if (cut.is_rough) return 'It runs into the next word, so you may hear the cut.'
  if (cut.kind === 'word') return 'Often a habit, but it can be part of the message.'
  if (cut.kind === 'unclear') return 'Perhaps an “um” that the transcript left out. Listen first.'
  return undefined
}
