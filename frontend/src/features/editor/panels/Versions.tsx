import { useMutation } from '@tanstack/react-query'

import { readVersion } from '@/api/editor'
import { useSaveChoices, type Choices } from '@/api/exports'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { useEditor } from '@/features/editor/editorContext'
import { formatDate } from '@/lib/format'

/** States that you kept, or exported. Going back is a normal change, so undo works. */
export function Versions() {
  const { edit, choices, change, saveNow } = useEditor()
  const keep = useSaveChoices(edit.id)
  const goBack = useMutation({
    mutationFn: (number: number) => readVersion(edit.id, number),
    onSuccess: (version) => change(version.choices as Choices),
  })
  const error = keep.error ?? goBack.error
  return (
    <section aria-label="Versions" className="space-y-3 border-t pt-6 text-sm">
      <div className="flex items-center justify-between gap-3">
        <h3 className="font-medium">Versions</h3>
        <Button
          size="sm"
          variant="outline"
          disabled={keep.isPending}
          onClick={() =>
            void saveNow().then(
              () => keep.mutate(choices),
              () => {},
            )
          }
        >
          Keep this state
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Your changes are saved by themselves. A version is a state that you can come back to. Every
        export makes one.
      </p>
      {error && <ErrorNotice error={error} />}
      {edit.versions.length > 0 && (
        <ul className="space-y-1">
          {edit.versions.map((version) => (
            <li key={version.number} className="flex items-center justify-between gap-3">
              <span className="min-w-0 text-muted-foreground">
                <span className="text-foreground">{version.number}</span>,{' '}
                {formatDate(version.created_at)}
                {version.is_exported && ', exported'}
              </span>
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Go back to version ${version.number}`}
                disabled={goBack.isPending}
                onClick={() => goBack.mutate(version.number)}
              >
                Go back
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
