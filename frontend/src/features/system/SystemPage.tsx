import { RefreshCwIcon } from 'lucide-react'

import { useRefreshSystem, useSystemReport, type CheckStatus } from '@/api/system'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { CheckCard } from '@/features/system/CheckCard'
import { SelfTestCard } from '@/features/system/SelfTestCard'
import { cn } from '@/lib/utils'

const HEADLINES: Record<CheckStatus, string> = {
  ok: 'Everything is running.',
  warning: 'Everything is running, with some limits.',
  error: 'Something needs your attention.',
}

export function SystemPage() {
  const report = useSystemReport()
  const refresh = useRefreshSystem()
  const error = report.error ?? refresh.error

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">System status</h1>
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {report.data && !error
              ? HEADLINES[report.data.status]
              : 'Checking every part of ClipForge.'}
          </p>
        </div>
        <div className="flex items-center gap-4">
          {report.data && (
            <p className="text-xs text-muted-foreground">
              Checked at {new Date(report.data.checked_at).toLocaleTimeString()}
            </p>
          )}
          <Button variant="outline" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
            <RefreshCwIcon
              className={cn(refresh.isPending && 'animate-spin motion-reduce:animate-none')}
            />
            Check again
          </Button>
        </div>
      </div>

      {error && <ErrorNotice error={error} />}

      <div
        className={cn(
          'grid gap-4 md:grid-cols-2 xl:grid-cols-3',
          // Old values stay visible while the backend is away, but look old.
          error && 'opacity-50',
        )}
      >
        {report.data
          ? report.data.checks.map((check) => <CheckCard key={check.id} check={check} />)
          : !error &&
            Array.from({ length: 6 }, (_, index) => (
              <Skeleton key={index} className="h-64 rounded-xl" />
            ))}
      </div>

      <SelfTestCard />
    </div>
  )
}
