import { PencilIcon, PlayIcon, RotateCcwIcon, ScissorsIcon } from 'lucide-react'
import { memo, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'

import type { TimelineSentence, TimelineWord } from '@/api/editor'
import { Button } from '@/components/ui/button'
import { useClock } from '@/features/editor/clock'
import { CorrectDialog } from '@/features/editor/CorrectDialog'
import { useEditor } from '@/features/editor/editorContext'
import { contains, type Span } from '@/features/editor/time'
import { cutAt, isCutOut } from '@/features/editor/useEditorState'
import { findCurrent } from '@/features/transcript/usePlayback'
import { cn } from '@/lib/utils'

/** The words of the clip. Whatever you delete here disappears from the video. */
export function TextPanel({
  words,
  notice,
  className,
}: {
  words: TimelineWord[]
  notice: string | null
  className?: string
}) {
  const { timeline, choices, plan, clock, preview, selection, select, cutSelection } = useEditor()
  // The word where a selection began, and the one with the keyboard focus.
  const [anchor, setAnchor] = useState(0)
  const [cursor, setCursor] = useState(0)
  const [correcting, setCorrecting] = useState<TimelineSentence | null>(null)
  const isDragging = useRef(false)
  const list = useRef<HTMLDivElement>(null)

  const current = useClock(clock, (now) => {
    const index = findCurrent(words, now)
    return index >= 0 && now < words[index]!.end_ms + 300 ? index : -1
  })
  const { isPlaying } = preview
  useEffect(() => {
    if (!isPlaying || current < 0) return
    list.current?.querySelector(`[data-word="${current}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [current, isPlaying])

  useEffect(() => {
    const stop = () => {
      isDragging.current = false
    }
    window.addEventListener('pointerup', stop)
    return () => window.removeEventListener('pointerup', stop)
  }, [])

  const clip = useMemo(
    () => ({ start_ms: choices.start_ms, end_ms: choices.end_ms }),
    [choices.start_ms, choices.end_ms],
  )
  const spanOf = (from: number, to: number): Span => ({
    start_ms: words[Math.min(from, to)]!.start_ms,
    end_ms: words[Math.max(from, to)]!.end_ms,
  })
  const choose = (index: number, { extend = false, jump = true } = {}) => {
    const from = extend ? anchor : index
    if (!extend) setAnchor(index)
    setCursor(index)
    select(spanOf(from, index))
    if (jump && !extend) preview.seek(words[index]!.start_ms + 1)
  }

  const move = (event: KeyboardEvent) => {
    const steps: Record<string, number> = {
      ArrowLeft: -1,
      ArrowRight: 1,
      ArrowUp: -8,
      ArrowDown: 8,
    }
    const step = steps[event.key]
    const target = event.key === 'Home' ? 0 : event.key === 'End' ? words.length - 1 : null
    if (step === undefined && target === null) return
    event.preventDefault()
    event.stopPropagation()
    const index = Math.min(words.length - 1, Math.max(0, target ?? cursor + step!))
    choose(index, { extend: event.shiftKey })
    list.current?.querySelector<HTMLElement>(`[data-word="${index}"]`)?.focus()
  }

  // The number of the first word of each sentence.
  const firsts = useMemo(() => {
    let count = 0
    return timeline?.sentences.map((item) => (count += item.words.length) - item.words.length) ?? []
  }, [timeline])
  const chosen = selection ? words.filter((word) => contains(selection, word)) : []
  const isOut = selection !== null && isCutOut(selection, words, plan.cuts)
  const sentence = selection
    ? timeline?.sentences.find((item) => item.words.some((word) => contains(selection, word)))
    : undefined

  return (
    <section aria-label="Text of the clip" className={cn('flex min-h-0 flex-col', className)}>
      <div className="flex min-h-12 flex-wrap items-center gap-2 border-b px-4 py-2 text-xs text-muted-foreground">
        {selection ? (
          <>
            <Button size="sm" variant={isOut ? 'outline' : 'default'} onClick={cutSelection}>
              {isOut ? <RotateCcwIcon /> : <ScissorsIcon />}
              {isOut ? 'Put back' : 'Cut out'}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                preview.seek(selection.start_ms + 1)
                if (!isPlaying) preview.toggle()
              }}
            >
              <PlayIcon />
              Play from here
            </Button>
            {sentence && (
              <Button size="sm" variant="ghost" onClick={() => setCorrecting(sentence)}>
                <PencilIcon />
                Correct
              </Button>
            )}
            <span className="tabular-nums">
              {chosen.length === 1 ? '1 word' : `${chosen.length} words`},{' '}
              {((selection.end_ms - selection.start_ms) / 1000).toFixed(1)} s
            </span>
          </>
        ) : (
          <p>Click a word to jump there. Select words and press Delete to cut them out.</p>
        )}
      </div>
      {notice && (
        <p role="alert" className="border-b px-4 py-2 text-sm text-warning">
          {notice}
        </p>
      )}
      <div
        ref={list}
        // A <select> cannot flow like a text, and a word cannot be crossed out in it.
        // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
        role="listbox"
        tabIndex={-1}
        aria-multiselectable
        aria-label="Words"
        onKeyDown={move}
        onFocus={(event) => {
          const number = numberOf(event.target)
          if (number !== null) setCursor(number)
        }}
        // One listener for all words. Hundreds of them would make every change slow.
        onPointerDown={(event) => {
          const number = numberOf(event.target)
          if (number === null || event.button !== 0) return
          isDragging.current = true
          choose(number, { extend: event.shiftKey })
        }}
        onPointerOver={(event) => {
          const number = isDragging.current ? numberOf(event.target) : null
          if (number !== null && number !== cursor) choose(number, { extend: true })
        }}
        onClick={(event) => {
          const number = numberOf(event.target)
          // From the keyboard or a screen reader, there is no pointer before the click.
          if (number !== null && event.detail === 0) choose(number)
        }}
        onDoubleClick={(event) => {
          const number = numberOf(event.target)
          if (number === null) return
          const word = words[number]!
          setCorrecting(timeline?.sentences.find((item) => item.words.includes(word)) ?? null)
        }}
        className="min-h-0 flex-1 space-y-1.5 overflow-y-auto p-4 text-sm leading-7 select-none"
      >
        {timeline?.sentences.map((item, position) => (
          <div key={item.id}>
            {item.speaker && item.speaker !== timeline.sentences[position - 1]?.speaker && (
              <p className="pt-2 text-xs font-medium text-primary-text">{item.speaker}</p>
            )}
            <p lang={/[\u0900-\u097f]/.test(item.text) ? 'hi' : undefined}>
              {item.words.map((word, place) => {
                const number = firsts[position]! + place
                const cut = cutAt(plan.cuts, word)
                return (
                  <Word
                    key={`${word.start_ms}-${number}`}
                    word={word}
                    number={number}
                    isInside={contains(clip, word)}
                    isCut={cut !== undefined}
                    isCurrent={number === current}
                    isSelected={selection !== null && contains(selection, word)}
                    isTabStop={number === Math.min(cursor, words.length - 1)}
                  />
                )
              })}
            </p>
          </div>
        ))}
        {timeline && words.length === 0 && (
          <p className="text-muted-foreground">This part of the video has no transcript.</p>
        )}
      </div>
      {correcting && (
        <CorrectDialog
          key={correcting.id}
          sentence={correcting}
          onClose={() => setCorrecting(null)}
        />
      )}
    </section>
  )
}

function numberOf(target: EventTarget) {
  const word = target instanceof Element ? target.closest<HTMLElement>('[data-word]') : null
  return word ? Number(word.dataset.word) : null
}

/** Drawn again only when something about this word changes, and not with every picture. */
const Word = memo(function Word({
  word,
  number,
  isInside,
  isCut,
  isCurrent,
  isSelected,
  isTabStop,
}: {
  word: TimelineWord
  number: number
  isInside: boolean
  isCut: boolean
  isCurrent: boolean
  isSelected: boolean
  isTabStop: boolean
}) {
  return (
    <>
      <button
        type="button"
        data-word={number}
        tabIndex={isTabStop ? 0 : -1}
        // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
        role="option"
        aria-selected={isSelected}
        aria-label={`${word.text}${isCut ? ', cut out' : isInside ? '' : ', not in the clip'}`}
        className={cn(
          'cursor-pointer rounded-sm px-px transition-colors hover:bg-muted',
          !isInside && 'text-muted-foreground/60',
          word.filler && 'italic',
          isCut && 'text-muted-foreground line-through decoration-destructive decoration-2',
          isCurrent && !isSelected && 'bg-accent text-accent-foreground',
          isSelected && 'bg-primary text-primary-foreground hover:bg-primary',
        )}
      >
        {word.text}
      </button>{' '}
    </>
  )
})
