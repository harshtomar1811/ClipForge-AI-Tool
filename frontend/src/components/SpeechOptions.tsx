import { useSourceOptions } from '@/api/projects'
import { LANGUAGES, type LanguageChoice, type TranscriptRequest } from '@/api/transcripts'
import { Select } from '@/components/ui/input'

export const DEFAULT_SPEECH: TranscriptRequest = { language: 'auto', speaker_count: null }

const EXPLANATIONS: Record<LanguageChoice, string> = {
  auto: 'Chooses between English and Hindi. Pick Hinglish yourself if you want Roman letters.',
  en: 'Written as spoken.',
  hi: 'Written in Devanagari: मैं ठीक हूँ',
  hinglish: 'Hindi written in Roman letters: main theek hoon',
}

/** What language is spoken, and by how many people. */
export function SpeechOptions({
  value,
  onChange,
}: {
  value: TranscriptRequest
  onChange: (value: TranscriptRequest) => void
}) {
  const speech = useSourceOptions().data?.speech
  const isMissing =
    speech &&
    (value.language === 'auto'
      ? !speech.can_detect_language
      : !speech.languages.includes(value.language))
  const wantsSpeakers = value.speaker_count !== 1

  return (
    <div className="space-y-3">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="grid gap-2 text-sm font-medium">
          <span>Spoken language</span>
          <Select
            value={value.language}
            onChange={(event) =>
              onChange({ ...value, language: event.target.value as LanguageChoice })
            }
          >
            {Object.entries(LANGUAGES).map(([language, label]) => (
              <option key={language} value={language}>
                {label}
              </option>
            ))}
          </Select>
        </label>
        <label className="grid gap-2 text-sm font-medium">
          <span>People who speak</span>
          <Select
            value={value.speaker_count ?? ''}
            onChange={(event) =>
              onChange({
                ...value,
                speaker_count: event.target.value ? Number(event.target.value) : null,
              })
            }
          >
            <option value="">Find out automatically</option>
            <option value={1}>One person</option>
            {[2, 3, 4, 5, 6].map((count) => (
              <option key={count} value={count}>
                {count} people
              </option>
            ))}
          </Select>
        </label>
      </div>
      <p className="text-sm text-muted-foreground">{EXPLANATIONS[value.language]}</p>
      {isMissing && (
        <output className="block text-sm text-warning">
          The speech model for this choice is not installed yet. Run{' '}
          <code className="font-mono">.\clipforge models</code> first.
        </output>
      )}
      {!isMissing && speech && wantsSpeakers && !speech.can_separate_speakers && (
        <output className="block text-sm text-muted-foreground">
          All text will belong to one speaker, because the model for telling speakers apart is not
          installed. <code className="font-mono">.\clipforge models speakers</code> explains how to
          get it.
        </output>
      )}
    </div>
  )
}
