import { CheckIcon, PencilIcon, PlayIcon, StarIcon } from 'lucide-react'
import { Fragment, memo, useEffect, useRef, useState } from 'react'

import type { Segment, Speaker, Word } from '@/api/transcripts'
import { Button } from '@/components/ui/button'
import { speakerColor } from '@/features/transcript/speakerColors'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Below this, the model was guessing. */
export const UNSURE = 0.5

export type SegmentChange = { text?: string; speaker_id?: string; is_checked?: boolean }

type SegmentRowProps = {
  segment: Segment
  speakers: Speaker[]
  // The number of the word that is spoken now. -1: this sentence is not playing.
  playing: number
  onPlay: (milliseconds: number) => void
  onChange: (segmentId: string, change: SegmentChange) => Promise<unknown>
  // `toHere`: everything from the last star to this sentence.
  onStar: (segment: Segment, toHere: boolean) => void
}

/** One sentence. Click a word to listen to it, or the pencil to correct the text. */
export const SegmentRow = memo(function SegmentRow({
  segment,
  speakers,
  playing,
  onPlay,
  onChange,
  onStar,
}: SegmentRowProps) {
  const [draft, setDraft] = useState<string | null>(null)
  const row = useRef<HTMLLIElement>(null)
  const speaker = speakers.find((item) => item.id === segment.speaker_id)
  const isPlaying = playing >= 0

  useEffect(() => {
    if (isPlaying) row.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [isPlaying])

  return (
    <li
      ref={row}
      // The browser skips the drawing of sentences that are far away.
      className={cn(
        'scroll-my-24 rounded-lg px-3 py-2.5 transition-colors [contain-intrinsic-size:auto_5rem] [content-visibility:auto]',
        isPlaying ? 'bg-accent' : 'hover:bg-muted/50',
        segment.is_starred && 'shadow-[inset_3px_0_0_var(--warning)]',
      )}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <button
          type="button"
          aria-label={`Play from ${formatDuration(segment.start_ms)}`}
          onClick={() => onPlay(segment.start_ms)}
          className="flex cursor-pointer items-center gap-1 rounded-sm text-muted-foreground tabular-nums hover:text-foreground"
        >
          <PlayIcon aria-hidden className="size-3" />
          {formatDuration(segment.start_ms)}
        </button>
        {speakers.length > 1 ? (
          <select
            aria-label="Speaker"
            value={segment.speaker_id ?? ''}
            onChange={(event) => void onChange(segment.id, { speaker_id: event.target.value })}
            className={cn(
              'cursor-pointer rounded-sm bg-transparent font-medium',
              speaker ? speakerColor(speaker.position) : 'text-muted-foreground',
            )}
          >
            {!speaker && <option value="">Unknown</option>}
            {speakers.map((item) => (
              <option key={item.id} value={item.id} className="bg-popover text-foreground">
                {item.label}
              </option>
            ))}
          </select>
        ) : (
          speaker && (
            <span className={cn('font-medium', speakerColor(speaker.position))}>
              {speaker.label}
            </span>
          )
        )}
        <span className="ml-auto flex items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            className="h-7 px-2"
            aria-pressed={segment.is_starred}
            title="You would publish this moment. Hold Shift to mark everything up to here."
            onClick={(event) => onStar(segment, event.shiftKey)}
          >
            <StarIcon className={segment.is_starred ? 'fill-warning text-warning' : undefined} />
            <span className="sr-only">Star</span>
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 px-2"
            aria-pressed={segment.is_checked}
            title="You listened to this sentence, and the text is right"
            onClick={() => void onChange(segment.id, { is_checked: !segment.is_checked })}
          >
            <CheckIcon className={segment.is_checked ? 'text-success' : undefined} />
            {segment.is_checked ? 'Checked' : 'Check'}
          </Button>
          {draft === null && (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2"
              onClick={() => setDraft(segment.text)}
            >
              <PencilIcon />
              <span className="sr-only">Correct this sentence</span>
            </Button>
          )}
        </span>
      </div>

      {draft === null ? (
        <Words segment={segment} playing={playing} onPlay={onPlay} />
      ) : (
        <Editor
          draft={draft}
          original={segment.original_text}
          onDraft={setDraft}
          onSave={() => onChange(segment.id, { text: draft }).then(() => setDraft(null))}
          onClose={() => setDraft(null)}
        />
      )}
    </li>
  )
})

function describeWord(word: Word) {
  if (word.filler === 'sound') return 'Filler sound'
  if (word.filler === 'word') return 'Often a filler word'
  if (word.confidence !== null && word.confidence < UNSURE) return 'The model was unsure here'
  return undefined
}

function Words({
  segment,
  playing,
  onPlay,
}: {
  segment: Segment
  playing: number
  onPlay: (milliseconds: number) => void
}) {
  if (segment.words.length === 0) {
    return <p className="mt-1 text-sm text-muted-foreground italic">No text</p>
  }
  return (
    // The time button above does the same for the keyboard.
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/click-events-have-key-events
    <p
      lang={/[\u0900-\u097f]/.test(segment.text) ? 'hi' : undefined}
      className="mt-1 cursor-pointer text-[0.95rem] leading-7"
      onClick={(event) => {
        const index = (event.target as HTMLElement).dataset.word
        if (index) onPlay(segment.words[Number(index)]!.start_ms)
      }}
    >
      {segment.words.map((word, index) => (
        <Fragment key={index}>
          <span
            data-word={index}
            title={describeWord(word)}
            className={cn(
              'rounded-sm px-0.5 hover:bg-muted',
              word.filler === 'sound' && 'text-muted-foreground line-through decoration-dotted',
              word.filler === 'word' && 'underline decoration-muted-foreground decoration-dotted',
              word.confidence !== null &&
                word.confidence < UNSURE &&
                'underline decoration-warning decoration-wavy underline-offset-4',
              index === playing && 'bg-primary text-primary-foreground hover:bg-primary',
            )}
          >
            {word.text}
          </span>{' '}
        </Fragment>
      ))}
    </p>
  )
}

function focusAtEnd(field: HTMLTextAreaElement | null) {
  field?.focus()
  field?.setSelectionRange(field.value.length, field.value.length)
}

function Editor({
  draft,
  original,
  onDraft,
  onSave,
  onClose,
}: {
  draft: string
  original: string
  onDraft: (text: string) => void
  onSave: () => Promise<void>
  onClose: () => void
}) {
  const [isSaving, setIsSaving] = useState(false)
  async function save() {
    setIsSaving(true)
    // A failed save keeps the field open, so your text is not lost.
    await onSave().catch(() => setIsSaving(false))
  }
  return (
    <form
      className="mt-2 space-y-2"
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
    >
      <textarea
        ref={focusAtEnd}
        aria-label="Corrected text"
        rows={Math.max(2, Math.ceil(draft.length / 70))}
        maxLength={5000}
        value={draft}
        onChange={(event) => onDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Escape') onClose()
          if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault()
            void save()
          }
        }}
        className="w-full resize-y rounded-md border border-input bg-background px-3 py-2 text-[0.95rem] leading-7"
      />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={isSaving}>
          Save
        </Button>
        <Button variant="ghost" size="sm" onClick={onClose}>
          Cancel
        </Button>
        {draft !== original && (
          <Button variant="ghost" size="sm" onClick={() => onDraft(original)}>
            Original text
          </Button>
        )}
        <span className="text-xs text-muted-foreground">Enter saves, Esc cancels</span>
      </div>
    </form>
  )
}
