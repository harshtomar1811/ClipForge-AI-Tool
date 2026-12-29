import type { PartSnapshot } from '@/api/editor'
import type { Choices } from '@/api/exports'

/** One state of the edit. `parts` is null until you change the vertical frame. */
export type Edit = { choices: Choices; parts: PartSnapshot[] | null }

export type History = {
  past: Edit[]
  present: Edit
  future: Edit[]
  /** Changes with the same name in a row become one step, for example typed letters. */
  merge: string | null
}

export type HistoryAction =
  | { type: 'change'; changes: Partial<Choices>; merge?: string }
  | { type: 'crop'; before: PartSnapshot[]; after: PartSnapshot[] }
  /** The next change is a step of its own. */
  | { type: 'settle' }
  | { type: 'undo' }
  | { type: 'redo' }
  /** Somebody else changed the clip, or an old version is loaded from outside. */
  | { type: 'load'; choices: Choices }
  /** The clip was framed again, so old layouts do not fit any more. */
  | { type: 'reframed' }

/** The manual asks for 50. Each step is small, because most of its data is shared. */
export const MOST_STEPS = 300

export function startHistory(choices: Choices): History {
  return { past: [], present: { choices, parts: null }, future: [], merge: null }
}

/** The only place that changes an edit. That is what makes undo reliable. */
export function reduceHistory(state: History, action: HistoryAction): History {
  switch (action.type) {
    case 'change': {
      const choices = { ...state.present.choices, ...action.changes }
      if (isSame(choices, state.present.choices)) return state
      const present = { ...state.present, choices }
      const merge = action.merge ?? null
      if (merge !== null && merge === state.merge) return { ...state, present, future: [] }
      return { ...push(state, present), merge }
    }
    case 'crop': {
      // Until now, nobody had to know the layouts. The first change tells what they were.
      const known = state.present.parts ? state : withParts(state, () => action.before)
      return push(known, { ...known.present, parts: action.after })
    }
    case 'settle':
      return state.merge === null ? state : { ...state, merge: null }
    case 'undo': {
      const previous = state.past.at(-1)
      if (!previous) return state
      return {
        past: state.past.slice(0, -1),
        present: previous,
        future: [state.present, ...state.future],
        merge: null,
      }
    }
    case 'redo': {
      const [next, ...future] = state.future
      if (!next) return state
      return { past: [...state.past, state.present], present: next, future, merge: null }
    }
    case 'load':
      return startHistory(action.choices)
    case 'reframed':
      return withParts(state, () => null)
  }
}

function push(state: History, present: Edit): History {
  return {
    past: [...state.past, state.present].slice(-MOST_STEPS),
    present,
    future: [],
    merge: null,
  }
}

function withParts(state: History, parts: () => PartSnapshot[] | null): History {
  const change = (edit: Edit) => ({ ...edit, parts: parts() })
  return {
    ...state,
    past: state.past.map(change),
    present: change(state.present),
    future: state.future.map(change),
  }
}

function isSame(a: Choices, b: Choices) {
  return a === b || JSON.stringify(a) === JSON.stringify(b)
}
