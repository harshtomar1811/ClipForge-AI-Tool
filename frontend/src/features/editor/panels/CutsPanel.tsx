import type { Cut } from '@/api/exports'
import { CheckOption } from '@/components/CheckOption'
import { Slider } from '@/components/ui/slider'
import { describeCut, explainCut } from '@/features/editor/describeCut'
import { useEditor } from '@/features/editor/editorContext'
import { allWords } from '@/features/editor/time'
import { putBack } from '@/features/editor/useEditorState'
import { formatDuration } from '@/lib/format'

/** What is cut out between the words, with a switch for every single piece. */
export function CutsPanel() {
  const { choices, plan, timeline, change, preview, select } = useEditor()
  const saved = plan.original_ms - plan.length_ms
  const removed = plan.cuts.filter((cut) => cut.is_on).length

  const toggle = (cut: Cut) => {
    if (cut.kind === 'own') {
      change(putBack(choices, cut, allWords(timeline), [cut]))
      return
    }
    const { switched } = choices
    change({
      switched: switched.includes(cut.key)
        ? switched.filter((key) => key !== cut.key)
        : [...switched, cut.key],
    })
  }
  return (
    <div className="space-y-5">
      <p className="text-sm tabular-nums">
        {saved >= 100
          ? `${(saved / 1000).toFixed(1)} seconds shorter`
          : 'Nothing is cut out of this clip'}
      </p>
      <CheckOption
        label="Shorten long pauses"
        text="A short breath always stays. Laughter and music are never cut."
        isOn={choices.shorten_silences}
        onChange={(isOn) => change({ shorten_silences: isOn })}
      />
      {choices.shorten_silences && (
        <Slider
          label="Shorten pauses longer than"
          shown={`${(choices.longest_gap_ms / 1000).toFixed(1)} s`}
          min={300}
          max={2_000}
          step={100}
          value={Math.min(2_000, choices.longest_gap_ms)}
          onChange={(longest_gap_ms) => change({ longest_gap_ms }, 'longest_gap_ms')}
        />
      )}
      <CheckOption
        label="Remove “um” and “uh”"
        text="Only where nobody will hear the cut."
        isOn={choices.remove_fillers}
        onChange={(isOn) => change({ remove_fillers: isOn })}
      />
      {plan.cuts.length > 0 && (
        <div className="space-y-3 border-t pt-5">
          <h3 className="text-sm font-medium">
            Piece by piece: {removed} of {plan.cuts.length} cut out
          </h3>
          <ul className="space-y-3">
            {plan.cuts.map((cut) => (
              <li key={cut.key} className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <CheckOption
                    label={describeCut(cut)}
                    text={explainCut(cut)}
                    isOn={cut.is_on}
                    onChange={() => toggle(cut)}
                  />
                </div>
                <button
                  type="button"
                  aria-label={`Show the cut at ${formatDuration(cut.start_ms - plan.start_ms)}`}
                  onClick={() => {
                    select({ start_ms: cut.start_ms, end_ms: cut.end_ms })
                    // A second before it, so that you hear how it sounds.
                    preview.seek(Math.max(plan.start_ms, cut.start_ms - 1_000))
                  }}
                  className="cursor-pointer rounded-sm px-1.5 py-0.5 text-xs text-primary-text tabular-nums hover:bg-muted"
                >
                  {formatDuration(cut.start_ms - plan.start_ms)}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
