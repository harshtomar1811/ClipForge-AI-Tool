import { useEffect } from 'react'

import type { TimelineWord } from '@/api/editor'
import type { Editor } from '@/features/editor/editorContext'
import { endPoints, nearest, startPoints } from '@/features/editor/time'

export const SHORTCUTS = [
  { keys: 'Space', text: 'Play or pause' },
  { keys: 'I', text: 'The clip begins here, at the nearest word' },
  { keys: 'O', text: 'The clip ends here, at the nearest word' },
  { keys: 'Delete', text: 'Cut the selection out, or put it back' },
  { keys: ', and .', text: 'One picture back or forward' },
  { keys: 'Escape', text: 'Select nothing' },
  { keys: 'Ctrl + Z', text: 'Undo' },
  { keys: 'Ctrl + Shift + Z', text: 'Redo' },
  { keys: 'Arrows in the text', text: 'Go from word to word. With Shift, select them' },
  { keys: 'Arrows on a border', text: 'Trim to the next word. With Shift, by one picture' },
]

const PICTURE_MS = 40

type State = { words: TimelineWord[]; undo: () => void; redo: () => void }

export function useShortcuts(editor: Editor, { words, undo, redo }: State) {
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      const target = event.target instanceof Element ? event.target : document.body
      // Text fields have their own undo, and dialogs their own keys.
      if (target.closest('textarea, select, [role="dialog"], [role="alertdialog"]')) return
      const input = target.closest('input')
      if (input && !['range', 'checkbox', 'radio'].includes(input.type)) return
      const { preview, clock, timeline } = editor
      const act = (action: () => void) => {
        event.preventDefault()
        action()
      }
      const key = event.key.toLowerCase()
      if (event.ctrlKey || event.metaKey) {
        if (key === 'z') act(event.shiftKey ? redo : undo)
        if (key === 'y') act(redo)
        return
      }
      if (event.altKey) return
      switch (key) {
        case ' ':
          // On a button or a switch, the space key presses it. A word is only selected.
          if (target.closest('button:not([data-word]), input, summary, a')) return
          return act(preview.toggle)
        case 'i':
          if (!timeline) return
          return act(() => editor.trim('start', nearest(startPoints(words, timeline), clock.get())))
        case 'o':
          if (!timeline) return
          return act(() => editor.trim('end', nearest(endPoints(words, timeline), clock.get())))
        case 'delete':
        case 'backspace':
          return act(editor.cutSelection)
        case ',':
          return act(() => preview.seek(Math.max(0, clock.get() - PICTURE_MS)))
        case '.':
          return act(() => preview.seek(clock.get() + PICTURE_MS))
        case 'escape':
          return editor.select(null)
      }
    }
    window.addEventListener('keydown', press)
    return () => window.removeEventListener('keydown', press)
  })
}
