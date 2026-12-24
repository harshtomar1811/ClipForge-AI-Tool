import { CircleXIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import { ApiError } from '@/api/client'

/** Shows what went wrong, in the backend's own words when it sent any. */
export function ErrorNotice({ error, action }: { error: Error; action?: ReactNode }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-start gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm"
    >
      <CircleXIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="min-w-0 flex-1 space-y-1">
        <p>{error.message}</p>
        {error instanceof ApiError && error.requestId && (
          <p className="text-xs break-all text-muted-foreground">Request ID: {error.requestId}</p>
        )}
      </div>
      {action}
    </div>
  )
}
