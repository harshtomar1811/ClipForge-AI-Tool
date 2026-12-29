import { createContext, use } from 'react'

import type { Timeline } from '@/api/editor'
import type { Choices, ClipEdit, Plan } from '@/api/exports'
import type { Crop, Part } from '@/api/framing'
import type { SaveStatus } from '@/features/editor/autosave'
import type { Clock } from '@/features/editor/clock'
import type { Span } from '@/features/editor/time'
import type { Preview } from '@/features/editor/usePreview'

/** Everything that the parts of the editor share. */
export type Editor = {
  edit: ClipEdit
  choices: Choices
  plan: Plan
  timeline: Timeline | undefined
  crop: Crop | undefined
  clock: Clock
  preview: Preview

  /** Changes with the same `merge` in a row become one step for undo. */
  change: (changes: Partial<Choices>, merge?: string) => void
  /** After a change of the frame, which the backend has already saved. */
  cropChanged: (before: Crop, after: Crop) => void
  /** Shows a layout without saving it. */
  tryPart: (part: Part | null) => void

  selection: Span | null
  select: (selection: Span | null) => void
  /** Take the selection out, or put it back if it is out already. */
  cutSelection: () => void
  trim: (edge: 'start' | 'end', time: number, merge?: string) => void
  /** Shows more of the video before and after the clip. */
  showMore: () => void

  /** Waits until everything is saved. */
  saveNow: () => Promise<void>
  saveStatus: SaveStatus
}

export const EditorContext = createContext<Editor | null>(null)

export function useEditor(): Editor {
  const editor = use(EditorContext)
  if (!editor) throw new Error('This component belongs into the editor.')
  return editor
}
