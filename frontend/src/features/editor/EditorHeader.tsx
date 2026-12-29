import {
  ArrowLeftIcon,
  CircleCheckIcon,
  CloudOffIcon,
  DownloadIcon,
  KeyboardIcon,
  LoaderCircleIcon,
  Redo2Icon,
  Undo2Icon,
} from 'lucide-react'
import { Link, useSearchParams } from 'react-router'

import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTrigger } from '@/components/ui/dialog'
import { useEditor } from '@/features/editor/editorContext'
import { SHORTCUTS } from '@/features/editor/useShortcuts'

export function EditorHeader({
  state,
}: {
  state: { canUndo: boolean; canRedo: boolean; undo: () => void; redo: () => void }
}) {
  const { edit } = useEditor()
  const [, setQuery] = useSearchParams()
  return (
    <header className="flex min-h-14 flex-wrap items-center gap-2 border-b px-4 py-2">
      <Button asChild size="icon" variant="ghost">
        <Link to={`/clips/${edit.project_id}?view=accepted`} aria-label="Back to the clips">
          <ArrowLeftIcon />
        </Link>
      </Button>
      <h1 className="min-w-32 flex-1 truncate text-base font-semibold" title={edit.title}>
        {edit.title}
      </h1>
      <SaveState />
      <Button
        size="icon"
        variant="ghost"
        aria-label="Undo"
        title="Undo (Ctrl+Z)"
        disabled={!state.canUndo}
        onClick={state.undo}
      >
        <Undo2Icon />
      </Button>
      <Button
        size="icon"
        variant="ghost"
        aria-label="Redo"
        title="Redo (Ctrl+Shift+Z)"
        disabled={!state.canRedo}
        onClick={state.redo}
      >
        <Redo2Icon />
      </Button>
      <Shortcuts />
      <Button size="sm" onClick={() => setQuery({ tab: 'export' }, { replace: true })}>
        <DownloadIcon />
        <span className="max-sm:sr-only">Export clip</span>
      </Button>
    </header>
  )
}

function SaveState() {
  const { saveStatus } = useEditor()
  const [icon, text] =
    saveStatus === 'saved'
      ? [<CircleCheckIcon key="saved" className="size-4 text-success" />, 'Saved']
      : saveStatus === 'failed'
        ? [<CloudOffIcon key="failed" className="size-4 text-warning" />, 'Not saved yet']
        : saveStatus === 'conflict'
          ? [<CloudOffIcon key="conflict" className="size-4 text-warning" />, 'Not saved']
          : [<LoaderCircleIcon key="saving" className="size-4 animate-spin" />, 'Saving']
  return (
    <output className="flex items-center gap-1.5 px-2 text-xs text-muted-foreground">
      <span aria-hidden>{icon}</span>
      {text}
    </output>
  )
}

function Shortcuts() {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button size="icon" variant="ghost" aria-label="Keyboard" className="max-lg:hidden">
          <KeyboardIcon />
        </Button>
      </DialogTrigger>
      <DialogContent title="Keyboard" description="They work while no text field is active.">
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
          {SHORTCUTS.map(({ keys, text }) => (
            <div key={keys} className="contents">
              <dt>
                <kbd className="rounded-sm border bg-muted px-2 py-0.5 font-sans text-xs">
                  {keys}
                </kbd>
              </dt>
              <dd className="text-muted-foreground">{text}</dd>
            </div>
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  )
}
