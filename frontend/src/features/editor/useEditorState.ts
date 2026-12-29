import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'

import type { ApiError } from '@/api/client'
import {
  saveDraft,
  useCaptionOptions,
  useTimeline,
  type PartSnapshot,
  type TimelineWord,
} from '@/api/editor'
import { editsKey, usePlan, type Choices, type ClipEdit, type Cut, type Plan } from '@/api/exports'
import { useCrop, type Crop, type Part } from '@/api/framing'
import { Autosave, type SaveStatus } from '@/features/editor/autosave'
import { createClock } from '@/features/editor/clock'
import type { Editor } from '@/features/editor/editorContext'
import { reduceHistory, startHistory } from '@/features/editor/history'
import { addSpan, allWords, contains, removeSpan, type Span } from '@/features/editor/time'
import { useFonts, usePreview } from '@/features/editor/usePreview'
import { useSettled } from '@/lib/useSettled'

const SHORTEST_CLIP_MS = 1_000
const FIRST_AROUND = 15
const MOST_AROUND = 180
/** After this pause, typing goes on as a new step for undo. */
const NEW_STEP_MS = 800

/** The brain of the editor: what you changed, what follows from it, and saving. */
export function useEditorState(edit: ClipEdit) {
  const clipId = edit.id
  const client = useQueryClient()
  const [history, dispatch] = useReducer(reduceHistory, edit.choices as Choices, startHistory)
  const { choices } = history.present

  // Saving

  const [saveStatus, setSaveStatus] = useState<SaveStatus>('saved')
  const [autosave] = useState(
    () =>
      new Autosave(
        (draft) => saveDraft(clipId, draft),
        history.present,
        edit.revision,
        (status, saved, answer) => {
          setSaveStatus(status)
          if (!answer) return
          client.setQueryData<ClipEdit>(
            [...editsKey, clipId],
            (old) =>
              old && {
                ...old,
                choices: saved.choices,
                revision: answer.revision,
                saved_at: answer.saved_at,
              },
          )
        },
      ),
  )
  const { present } = history
  const lastParts = useRef(present.parts)
  useEffect(() => {
    autosave.change(present)
    if (lastParts.current === present.parts) return
    lastParts.current = present.parts
    // Undo brought other layouts back. Show them as soon as they are saved.
    void autosave
      .flush()
      .catch(() => {})
      .then(() => refreshFrame(client))
  }, [autosave, present, client])

  useEffect(() => {
    const leave = () => autosave.leave()
    window.addEventListener('pagehide', leave)
    return () => {
      window.removeEventListener('pagehide', leave)
      autosave.leave()
      autosave.stop()
      // Lists of clips show length and picture.
      void client.invalidateQueries({ queryKey: ['clips'] })
    }
  }, [autosave, client])

  // What follows from the choices

  const trial = usePlan(clipId, useSettled(choices, 50), true)
  const [lastPlan, setLastPlan] = useState<Plan>(edit.plan!)
  if (trial.data && trial.data !== lastPlan) setLastPlan(trial.data)
  const [tried, tryPart] = useState<Part | null>(null)
  const plan = useMemo(() => (tried ? withPart(lastPlan, tried) : lastPlan), [lastPlan, tried])

  const [around, setAround] = useState(FIRST_AROUND)
  const timeline = useTimeline(clipId, around)
  const words = useMemo(() => allWords(timeline.data), [timeline.data])
  const crop = useCrop(clipId)

  const [clock] = useState(() => createClock(choices.start_ms))
  const options = useCaptionOptions()
  const preview = usePreview(plan, useFonts(options.data?.fonts), clock)

  // Changing

  const settling = useRef<ReturnType<typeof setTimeout>>(undefined)
  const change = useCallback((changes: Partial<Choices>, merge?: string) => {
    clearTimeout(settling.current)
    dispatch({ type: 'change', changes, merge })
    if (merge) settling.current = setTimeout(() => dispatch({ type: 'settle' }), NEW_STEP_MS)
  }, [])

  const cropChanged = useCallback(
    (before: Crop, after: Crop) => {
      const parts = snapshot(after)
      autosave.acceptParts(parts)
      lastParts.current = parts
      dispatch({ type: 'crop', before: snapshot(before), after: parts })
      void refreshFrame(client)
    },
    [autosave, client],
  )

  const reframed = useCallback(() => {
    autosave.acceptParts(null)
    lastParts.current = null
    dispatch({ type: 'reframed' })
    void refreshFrame(client)
    void client.invalidateQueries({ queryKey: editsKey })
  }, [autosave, client])

  const [selection, select] = useState<Span | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const cutSelection = () => {
    if (!selection) return
    setNotice(null)
    if (isCutOut(selection, words, plan.cuts)) {
      change(putBack(choices, selection, words, plan.cuts))
      return
    }
    const clip = { start_ms: choices.start_ms, end_ms: choices.end_ms }
    const staying = words.filter(
      (word) => contains(clip, word) && !contains(selection, word) && !cutAt(plan.cuts, word),
    )
    if (staying.length === 0 && words.some((word) => contains(clip, word))) {
      setNotice('At least one word must stay in the clip.')
      return
    }
    change({ removed: addSpan(choices.removed, selection) })
  }

  const trim = (edge: 'start' | 'end', time: number, merge?: string) => {
    const low = timeline.data?.start_ms ?? 0
    const high = timeline.data?.end_ms ?? edit.video_ms
    const wanted = Math.round(Math.min(high, Math.max(low, time)))
    if (edge === 'start') {
      const start_ms = Math.min(wanted, choices.end_ms - SHORTEST_CLIP_MS)
      change({ start_ms }, merge)
      preview.seek(start_ms)
    } else {
      const end_ms = Math.max(wanted, choices.start_ms + SHORTEST_CLIP_MS)
      change({ end_ms }, merge)
      preview.seek(end_ms - 40)
    }
  }

  const editor: Editor = {
    edit,
    choices,
    plan,
    timeline: timeline.data,
    crop: crop.data,
    clock,
    preview,
    change,
    cropChanged,
    tryPart,
    selection,
    select: (next) => {
      setNotice(null)
      select(next)
    },
    cutSelection,
    trim,
    showMore: () => setAround((old) => Math.min(MOST_AROUND, old + 30)),
    saveNow: () => autosave.flush(),
    saveStatus,
  }
  return {
    editor,
    words,
    notice,
    planError: trial.error,
    canUndo: history.past.length > 0,
    canRedo: history.future.length > 0,
    undo: () => dispatch({ type: 'undo' }),
    redo: () => dispatch({ type: 'redo' }),
    reframed,
    saveError: saveStatus === 'failed' ? autosave.error : null,
    keepMine: () =>
      autosave.overwrite(Number((autosave.error as ApiError | null)?.details.revision ?? 0)),
  }
}

/** The layouts and everything drawn from them. */
function refreshFrame(client: ReturnType<typeof useQueryClient>) {
  return Promise.all(
    [['crops'], ['plan'], ['picture']].map((queryKey) => client.invalidateQueries({ queryKey })),
  )
}

export function snapshot(crop: Crop): PartSnapshot[] {
  return crop.parts.map((part) => ({
    start_ms: part.start_ms,
    end_ms: part.end_ms,
    layout: part.layout,
    people: part.people,
    windows: part.windows,
    reason: part.reason,
    confidence: part.confidence,
    is_manual: part.is_manual,
    is_checked: part.is_checked,
  }))
}

function withPart(plan: Plan, tried: Part): Plan {
  return {
    ...plan,
    parts: plan.parts.map((part) =>
      part.start_ms >= tried.start_ms && part.end_ms <= tried.end_ms
        ? { ...part, layout: tried.layout, windows: tried.windows }
        : part,
    ),
  }
}

// Cutting and putting back

export function cutAt(cuts: Cut[], word: Span) {
  return cuts.find((cut) => cut.is_on && contains(cut, word))
}

/** Everything in the selection is cut out already. */
export function isCutOut(selection: Span, words: TimelineWord[], cuts: Cut[]) {
  const inside = words.filter((word) => contains(selection, word))
  if (inside.length > 0) return inside.every((word) => cutAt(cuts, word))
  return cuts.some(
    (cut) =>
      cut.is_on && cut.start_ms <= selection.start_ms + 1 && cut.end_ms >= selection.end_ms - 1,
  )
}

/** Your own cuts disappear, and automatic ones are switched off. */
export function putBack(
  choices: Choices,
  selection: Span,
  words: TimelineWord[],
  cuts: Cut[],
): Partial<Choices> {
  const touched = cuts.filter(
    (cut) =>
      cut.is_on &&
      cut.kind !== 'own' &&
      cut.start_ms < selection.end_ms &&
      cut.end_ms > selection.start_ms,
  )
  const switched = touched.reduce(
    (keys, { key }) =>
      keys.includes(key) ? keys.filter((other) => other !== key) : [...keys, key],
    choices.switched,
  )
  const removed = choices.removed.flatMap((span) => {
    if (span.end_ms <= selection.start_ms || span.start_ms >= selection.end_ms) return [span]
    const hadWords = words.some((word) => contains(span, word))
    // Without its words, the rest of a cut would only be a jump for nothing.
    return removeSpan([span], selection).filter(
      (rest) => !hadWords || words.some((word) => contains(rest, word)),
    )
  })
  return { removed, switched }
}
