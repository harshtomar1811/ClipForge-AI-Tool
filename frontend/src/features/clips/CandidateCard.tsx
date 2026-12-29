import { CheckIcon, PauseIcon, PlayIcon, XIcon } from 'lucide-react'
import { memo, useState } from 'react'

import type { Candidate, Criterion, Decision } from '@/api/highlights'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { Span } from '@/features/clips/useClipPlayer'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

type CandidateCardProps = {
  projectId: string
  clip: Candidate
  criteria: Criterion[]
  isPlaying: boolean
  isBusy: boolean
  onPlay: (clip: Span) => void
  onStop: () => void
  onDecide: (decision: Decision) => void
}

/** One suggestion: the headline, the reason, and what is behind the score. */
export const CandidateCard = memo(function CandidateCard({
  projectId,
  clip,
  criteria,
  isPlaying,
  isBusy,
  onPlay,
  onStop,
  onDecide,
}: CandidateCardProps) {
  const [chosen, setChosen] = useState(0)
  const headline = clip.headlines[chosen] ?? clip.headlines[0]!

  return (
    <article
      aria-label={headline.text}
      className={cn(
        'rounded-xl border bg-card p-4 transition-colors sm:p-5',
        isPlaying && 'border-ring',
      )}
    >
      <div className="flex gap-4 sm:gap-6">
        <div className="relative shrink-0 self-start max-sm:contents">
          <img
            src={`/api/v1/projects/${projectId}/picture?time_ms=${clip.start_ms + 1_000}`}
            alt=""
            loading="lazy"
            className="aspect-video w-44 rounded-lg bg-muted object-cover max-sm:hidden"
          />
          <div className="sm:absolute sm:-right-3 sm:-bottom-3">
            <Score value={clip.total} />
          </div>
        </div>
        <div className="min-w-0 flex-1 space-y-3">
          <div className="space-y-1">
            <h2
              lang={languageOf(headline.text)}
              className="font-semibold text-balance wrap-anywhere"
            >
              {headline.text}
            </h2>
            <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground tabular-nums">
              {clip.rank !== null && <span>Place {clip.rank}</span>}
              <span>
                {formatDuration(clip.start_ms)} to {formatDuration(clip.end_ms)}
              </span>
              <span>{Math.round((clip.end_ms - clip.start_ms) / 1000)} seconds</span>
              {clip.status === 'accepted' && <Badge variant="success">Accepted</Badge>}
              {clip.status === 'rejected' && <Badge>Rejected</Badge>}
            </p>
          </div>
          <p className="text-sm text-muted-foreground">{clip.reason}</p>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => (isPlaying ? onStop() : onPlay(clip))}
            >
              {isPlaying ? <PauseIcon /> : <PlayIcon />}
              {isPlaying ? 'Stop' : 'Play'}
            </Button>
            {clip.status === 'suggested' ? (
              <>
                <Button
                  size="sm"
                  disabled={isBusy}
                  onClick={() =>
                    onDecide({ action: 'accept', candidateId: clip.id, title: headline.text })
                  }
                >
                  <CheckIcon />
                  Accept
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={isBusy}
                  onClick={() => onDecide({ action: 'reject', candidateId: clip.id })}
                >
                  <XIcon />
                  Reject
                </Button>
              </>
            ) : (
              <Button
                size="sm"
                variant="ghost"
                disabled={isBusy}
                onClick={() => onDecide({ action: 'restore', candidateId: clip.id })}
              >
                Undo
              </Button>
            )}
          </div>
          {clip.headlines.length > 1 && (
            <Headlines clip={clip} chosen={chosen} onChoose={setChosen} />
          )}
          <Reasons clip={clip} criteria={criteria} />
        </div>
      </div>
    </article>
  )
})

const languageOf = (text: string) => (/[\u0900-\u097f]/.test(text) ? 'hi' : undefined)

function Score({ value }: { value: number }) {
  return (
    <div
      className="grid size-14 shrink-0 place-items-center rounded-full"
      // The ring fills up with the score.
      style={{
        background: `radial-gradient(closest-side, var(--card) 80%, transparent 81%), conic-gradient(var(--primary-text) ${value}%, var(--muted) 0)`,
      }}
    >
      <span className="text-base font-semibold tabular-nums">
        <span className="sr-only">Score </span>
        {Math.round(value)}
        <span className="sr-only"> of 100</span>
      </span>
    </div>
  )
}

function Headlines({
  clip,
  chosen,
  onChoose,
}: {
  clip: Candidate
  chosen: number
  onChoose: (index: number) => void
}) {
  return (
    <details className="group text-sm">
      <summary className="w-fit cursor-pointer rounded-sm text-muted-foreground hover:text-foreground">
        Choose another headline
      </summary>
      <fieldset className="mt-2 space-y-1">
        <legend className="sr-only">Headline</legend>
        {clip.headlines.map((headline, index) => (
          <label
            key={headline.text}
            className="flex cursor-pointer items-start gap-3 rounded-md px-2 py-1.5 hover:bg-muted/50"
          >
            <input
              type="radio"
              name={`headline-${clip.id}`}
              checked={index === chosen}
              onChange={() => onChoose(index)}
              className="mt-1 accent-primary-hover"
            />
            <span lang={languageOf(headline.text)} className="wrap-anywhere">
              {headline.text}
              {headline.source === 'speaker' && (
                <span className="ml-2 text-xs text-muted-foreground">said in the clip</span>
              )}
            </span>
          </label>
        ))}
      </fieldset>
    </details>
  )
}

function Reasons({ clip, criteria }: { clip: Candidate; criteria: Criterion[] }) {
  const scores = new Map(clip.scores.map((score) => [score.criterion, score]))
  return (
    <details className="text-sm">
      <summary className="w-fit cursor-pointer rounded-sm text-muted-foreground hover:text-foreground">
        Why this score?
      </summary>
      <div className="mt-3 space-y-4">
        <dl className="space-y-3">
          {criteria.map(({ id, label, question }) => {
            const score = scores.get(id)
            if (score?.score == null) return null
            const percent = Math.round(score.score * 100)
            return (
              <div key={id} className="space-y-1">
                <dt className="flex items-center gap-3">
                  <span className="w-24 shrink-0">{label}</span>
                  <span aria-hidden className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
                    <span
                      className="block h-full rounded-full bg-primary-text"
                      style={{ width: `${percent}%` }}
                    />
                  </span>
                  <span className="w-8 text-right tabular-nums">{percent}</span>
                </dt>
                <dd className="text-xs text-muted-foreground sm:pl-27">
                  {question}
                  {score.rating && (
                    <>
                      {' '}
                      The model gave {score.rating.rating} of 5 for{' '}
                      <q lang={languageOf(score.rating.quote)}>{score.rating.quote}</q>
                    </>
                  )}
                </dd>
              </div>
            )
          })}
        </dl>
        <div>
          <p className="font-medium">What is said</p>
          <p lang={languageOf(clip.text)} className="mt-1 leading-7 text-muted-foreground">
            {clip.text}
          </p>
        </div>
      </div>
    </details>
  )
}
