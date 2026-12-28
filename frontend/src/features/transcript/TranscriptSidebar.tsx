import { useState } from 'react'

import { useRenameSpeaker, type Speaker, type Transcript } from '@/api/transcripts'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Card, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { speakerColor } from '@/features/transcript/speakerColors'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

export function Speakers({ transcript, projectId }: { transcript: Transcript; projectId: string }) {
  return (
    <Card aria-label="Speakers" className="space-y-4">
      <CardTitle>Speakers</CardTitle>
      <ul className="space-y-3">
        {transcript.speakers.map((speaker) => (
          <SpeakerName
            key={`${speaker.id}-${speaker.name}`}
            speaker={speaker}
            spokenMs={transcript.segments
              .filter((segment) => segment.speaker_id === speaker.id)
              .reduce((sum, segment) => sum + segment.end_ms - segment.start_ms, 0)}
            projectId={projectId}
          />
        ))}
      </ul>
    </Card>
  )
}

function SpeakerName({
  speaker,
  spokenMs,
  projectId,
}: {
  speaker: Speaker
  spokenMs: number
  projectId: string
}) {
  const [name, setName] = useState(speaker.name ?? '')
  const rename = useRenameSpeaker(projectId)
  function save() {
    if (name.trim() !== (speaker.name ?? '')) rename.mutate({ id: speaker.id, name })
  }
  return (
    <li className="space-y-2">
      <div className="flex items-center gap-3">
        <span
          aria-hidden
          className={cn('size-2.5 rounded-full bg-current', speakerColor(speaker.position))}
        />
        <Input
          aria-label={`Name of ${speaker.label}`}
          placeholder={speaker.label}
          maxLength={80}
          className="h-9 flex-1"
          value={name}
          onChange={(event) => setName(event.target.value)}
          onBlur={save}
          onKeyDown={(event) => event.key === 'Enter' && save()}
        />
        <span className="text-xs text-muted-foreground tabular-nums">
          {formatDuration(spokenMs)}
        </span>
      </div>
      {rename.error && <ErrorNotice error={rename.error} />}
    </li>
  )
}

/** How good the text is, measured with your corrections. Never a guess. */
export function Accuracy({ transcript }: { transcript: Transcript }) {
  const { checked_words, wrong_words, word_error_rate } = transcript.accuracy
  return (
    <Card aria-label="Accuracy" className="space-y-2">
      <CardTitle>Accuracy</CardTitle>
      {word_error_rate === null ? (
        <p className="text-sm text-muted-foreground">
          Listen to some sentences. Correct them, or mark them as checked. ClipForge then measures
          how many words were wrong.
        </p>
      ) : (
        <>
          <p className="text-2xl font-semibold tabular-nums">
            {(word_error_rate * 100).toFixed(1)}%
          </p>
          <p className="text-sm text-muted-foreground">
            wrong words, measured on the {checked_words} words you checked ({wrong_words} wrong).
            {checked_words < 100 && ' Check at least 100 words for a useful number.'}
          </p>
        </>
      )}
    </Card>
  )
}

/** How many moments you marked. Sentences with a star in a row are one moment. */
export function countMoments(segments: { is_starred: boolean }[]) {
  return segments.filter((item, index) => item.is_starred && !segments[index - 1]?.is_starred)
    .length
}

export function Moments({ transcript }: { transcript: Transcript }) {
  const count = countMoments(transcript.segments)
  return (
    <Card aria-label="Your moments" className="space-y-2">
      <CardTitle>Your moments</CardTitle>
      {count > 0 && (
        <p className="text-2xl font-semibold tabular-nums">
          {count}
          <span className="ml-2 text-sm font-normal text-muted-foreground">
            {count === 1 ? 'moment marked' : 'moments marked'}
          </span>
        </p>
      )}
      <p className="text-sm text-muted-foreground">
        Mark with a star what you would publish, before you look at the suggestions. Click the star
        of the first sentence, then hold Shift and click the last one.{' '}
        <code className="font-mono">.\clipforge evaluate-clips</code> compares your choice with
        ClipForge.
      </p>
    </Card>
  )
}

export function HowItWasMade({ transcript }: { transcript: Transcript }) {
  return (
    <Card aria-label="How it was made" className="space-y-4">
      <CardTitle>How it was made</CardTitle>
      <ul className="space-y-3 text-sm">
        {transcript.runs.map((run) => (
          <li key={run.model} className="space-y-1">
            <p>{run.model}</p>
            <p className="text-muted-foreground">
              {run.device}, took {formatDuration(run.seconds * 1000)}
              {run.gpu_memory_mb != null &&
                `, ${(run.gpu_memory_mb / 1024).toFixed(1)} GB of graphics memory`}
            </p>
            {run.notes?.map((note) => (
              <p key={note} className="text-warning">
                {note}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </Card>
  )
}
