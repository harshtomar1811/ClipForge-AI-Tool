import { CheckIcon, PencilIcon, XIcon } from 'lucide-react'
import { useState } from 'react'

import { useRenameProject, type ProjectDetail } from '@/api/projects'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

/** You asked to change the name, so the text field is ready for typing at once. */
function selectAll(input: HTMLInputElement | null) {
  input?.focus()
  input?.select()
}

/** The project's name, with a pencil to change it in place. */
export function ProjectTitle({ project }: { project: ProjectDetail }) {
  const [draft, setDraft] = useState<string | null>(null)
  const rename = useRenameProject(project.id)

  if (draft === null) {
    return (
      <div className="flex min-w-0 items-start gap-2">
        <h1 className="min-w-0 text-2xl font-semibold tracking-tight wrap-anywhere">
          {project.title}
        </h1>
        <Button
          variant="ghost"
          size="icon"
          className="-my-1"
          onClick={() => setDraft(project.title)}
        >
          <PencilIcon />
          <span className="sr-only">Rename</span>
        </Button>
      </div>
    )
  }

  return (
    <form
      className="w-full max-w-xl space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        rename.mutate(draft, { onSuccess: () => setDraft(null) })
      }}
    >
      <div className="flex gap-2">
        <Input
          aria-label="Project name"
          ref={selectAll}
          required
          maxLength={200}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => event.key === 'Escape' && setDraft(null)}
        />
        <Button type="submit" size="icon" disabled={!draft.trim() || rename.isPending}>
          <CheckIcon />
          <span className="sr-only">Save name</span>
        </Button>
        <Button variant="ghost" size="icon" onClick={() => setDraft(null)}>
          <XIcon />
          <span className="sr-only">Keep the old name</span>
        </Button>
      </div>
      {rename.error && <ErrorNotice error={rename.error} />}
    </form>
  )
}
