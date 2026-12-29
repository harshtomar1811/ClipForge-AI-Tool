import { Link } from 'react-router'

import { CheckOption } from '@/components/CheckOption'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Slider } from '@/components/ui/slider'
import { useEditor } from '@/features/editor/editorContext'
import { useLook } from '@/features/editor/useLook'

const HEADLINE_TIMES = [
  { value: '3', label: '3 s' },
  { value: '6', label: '6 s' },
  { value: '0', label: 'Whole clip' },
]

const HIGHLIGHTS = [
  { value: 'colour', label: 'Colour' },
  { value: 'box', label: 'Box' },
  { value: 'none', label: 'None' },
] as const

/** What is written into the picture: captions and headline. */
export function CaptionsPanel() {
  const { edit, choices, change } = useEditor()
  const { look, setLook, options, turnOn } = useLook()
  const suggestions = edit.headlines.filter((text) => text !== choices.headline)
  return (
    <div className="space-y-6">
      <div className="space-y-4">
        <CheckOption
          label="Captions"
          text="Every word lights up when it is spoken."
          isOn={choices.captions !== null}
          onChange={(isOn) => (isOn ? turnOn() : change({ captions: null }))}
        />
        {look && (
          <>
            <div className="space-y-2">
              <p aria-hidden className="text-sm">
                The spoken word
              </p>
              <SegmentedControl
                label="How the spoken word stands out"
                options={[...HIGHLIGHTS]}
                value={look.highlight}
                onChange={(highlight) => setLook({ highlight })}
              />
            </div>
            <Slider
              label="Words at once"
              shown={String(look.most_words)}
              min={options?.most_words.smallest}
              max={options?.most_words.largest}
              step={1}
              value={look.most_words}
              onChange={(most_words) => setLook({ most_words }, 'most_words')}
            />
            <CheckOption
              label="Capital letters"
              isOn={look.uppercase}
              onChange={(uppercase) => setLook({ uppercase })}
            />
            <CheckOption
              label="Commas and full stops"
              isOn={look.punctuation}
              onChange={(punctuation) => setLook({ punctuation })}
            />
          </>
        )}
        <p className="text-xs text-muted-foreground">
          Is a word wrong? Double-click it in the text to correct it, or open the{' '}
          <Link
            to={`/projects/${edit.project_id}/transcript`}
            className="rounded-sm text-primary-text hover:underline"
          >
            whole transcript
          </Link>
          .
        </p>
      </div>
      <div className="space-y-4 border-t pt-6">
        <label className="grid gap-2 text-sm">
          <span className="font-medium">Headline</span>
          <textarea
            rows={2}
            maxLength={120}
            placeholder="No headline"
            value={choices.headline}
            onChange={(event) =>
              // A headline is one text. The rows are arranged by themselves.
              change({ headline: event.target.value.replaceAll('\n', ' ') }, 'headline')
            }
            className="w-full resize-none rounded-md border border-input bg-background p-3 text-sm placeholder:text-muted-foreground"
          />
        </label>
        {choices.headline.trim() && (
          <SegmentedControl
            label="How long the headline stays"
            options={HEADLINE_TIMES}
            value={String(choices.headline_seconds)}
            onChange={(seconds) => change({ headline_seconds: Number(seconds) })}
          />
        )}
        {suggestions.length > 0 && (
          <div className="space-y-2">
            <p className="text-xs text-muted-foreground">Suggestions</p>
            <ul className="space-y-1">
              {suggestions.map((text) => (
                <li key={text}>
                  <button
                    type="button"
                    onClick={() => change({ headline: text.slice(0, 120) })}
                    className="w-full cursor-pointer rounded-md px-3 py-2 text-left text-sm wrap-anywhere hover:bg-muted"
                  >
                    {text}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  )
}
