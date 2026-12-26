import { CopyIcon } from 'lucide-react'
import { Link } from 'react-router'

import type { ApiError } from '@/api/client'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'

/** Shows an import error. For a video you already have, it offers both ways on. */
export function ImportError({ error, onAddAgain }: { error: Error; onAddAgain: () => void }) {
  const { code, details } = error as Partial<ApiError>
  if (code !== 'duplicate_video') return <ErrorNotice error={error} />
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm"
    >
      <CopyIcon aria-hidden className="size-4 shrink-0 text-warning" />
      <p className="min-w-52 flex-1">{error.message}</p>
      <div className="flex flex-wrap gap-2">
        <Button asChild size="sm">
          <Link to={`/projects/${String(details?.project_id)}`}>Open that project</Link>
        </Button>
        <Button size="sm" variant="outline" onClick={onAddAgain}>
          Add it again
        </Button>
      </div>
    </div>
  )
}
