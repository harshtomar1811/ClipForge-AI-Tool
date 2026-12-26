import { CircleCheckIcon, CircleXIcon, UploadIcon } from 'lucide-react'
import { Link, useLocation } from 'react-router'

import { Progress } from '@/components/ui/progress'
import { useUpload, type UploadState } from '@/features/new-project/uploadContext'
import { cn } from '@/lib/utils'

function describe(upload: Exclude<UploadState, { status: 'idle' }>) {
  switch (upload.status) {
    case 'sending': {
      const percent = Math.floor((upload.sent / Math.max(upload.file.size, 1)) * 100)
      return { icon: UploadIcon, text: `Uploading, ${percent}%`, percent, to: '/new' }
    }
    case 'done':
      return { icon: CircleCheckIcon, text: 'Upload finished', to: `/projects/${upload.projectId}` }
    case 'failed':
      return { icon: CircleXIcon, text: 'Upload failed', to: '/new' }
  }
}

/** The small upload display in the sidebar, for when you are on another page. */
export function UploadStatus({
  compact,
  onNavigate,
}: {
  compact: boolean
  onNavigate?: () => void
}) {
  const { upload, dismiss } = useUpload()
  const { pathname } = useLocation()
  if (upload.status === 'idle' || pathname === '/new') return null

  const { icon: Icon, text, percent, to } = describe(upload)
  return (
    <Link
      to={to}
      title={compact ? text : undefined}
      onClick={() => {
        if (upload.status === 'done') dismiss()
        onNavigate?.()
      }}
      className={cn(
        'm-3 space-y-2 rounded-lg border bg-card p-3 text-sm transition-colors hover:bg-muted',
        compact && 'grid place-items-center px-0',
      )}
    >
      <span className="flex items-center gap-2 font-medium">
        <Icon aria-hidden className="size-4 shrink-0 text-primary-text" />
        <span className={compact ? 'sr-only' : undefined}>{text}</span>
      </span>
      {!compact && (
        <span className="block truncate text-xs text-muted-foreground">{upload.file.name}</span>
      )}
      {!compact && percent !== undefined && (
        <Progress value={percent} aria-label="Upload progress" className="h-1.5" />
      )}
    </Link>
  )
}
