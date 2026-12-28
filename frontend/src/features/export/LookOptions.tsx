import { Link } from 'react-router'

import { useCaptionTemplates, type Choices } from '@/api/exports'
import { CheckOption } from '@/components/CheckOption'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Card, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'

type OptionsProps = { choices: Choices; onChange: (changes: Partial<Choices>) => void }

const NO_CAPTIONS = 'none'

export function CaptionOptions({
  projectId,
  choices,
  onChange,
}: OptionsProps & { projectId: string }) {
  const templates = useCaptionTemplates().data ?? []
  return (
    <Card aria-label="Captions" className="space-y-4">
      <CardTitle>Captions</CardTitle>
      <SegmentedControl
        label="Style of the captions"
        options={[
          ...templates.map(({ id, name }) => ({ value: id, label: name })),
          { value: NO_CAPTIONS, label: 'None' },
        ]}
        value={choices.captions ?? NO_CAPTIONS}
        onChange={(id) => onChange({ captions: id === NO_CAPTIONS ? null : id })}
      />
      <p className="text-sm text-muted-foreground">
        The words come from the{' '}
        <Link
          to={`/projects/${projectId}/transcript`}
          className="rounded-sm text-primary-text hover:underline"
        >
          transcript
        </Link>
        . If one is wrong, correct it there first.
      </p>
    </Card>
  )
}

const HEADLINE_TIMES = [
  { value: '3', label: '3 seconds' },
  { value: '6', label: '6 seconds' },
  { value: '0', label: 'Whole clip' },
]

export function HeadlineOptions({ choices, onChange }: OptionsProps) {
  return (
    <Card aria-label="Headline" className="space-y-4">
      <CardTitle>Headline</CardTitle>
      <Input
        aria-label="Text of the headline"
        placeholder="No headline"
        maxLength={120}
        value={choices.headline}
        onChange={(event) => onChange({ headline: event.target.value })}
      />
      {choices.headline.trim() && (
        <SegmentedControl
          label="How long the headline stays"
          options={HEADLINE_TIMES}
          value={String(choices.headline_seconds)}
          onChange={(seconds) => onChange({ headline_seconds: Number(seconds) })}
        />
      )}
    </Card>
  )
}

export function MoreOptions({ choices, zooms, onChange }: OptionsProps & { zooms: number }) {
  return (
    <Card aria-label="More" className="space-y-4">
      <CardTitle>More</CardTitle>
      <CheckOption
        label="Slow zooms"
        text={
          choices.zooms && zooms === 0
            ? 'No good moment for a zoom was found in this clip.'
            : 'The picture comes a little closer at important words.'
        }
        isOn={choices.zooms}
        onChange={(isOn) => onChange({ zooms: isOn })}
      />
      <CheckOption
        label="Even loudness"
        text="Quiet recordings get louder, loud ones quieter, as online videos usually are."
        isOn={choices.even_loudness}
        onChange={(isOn) => onChange({ even_loudness: isOn })}
      />
    </Card>
  )
}
