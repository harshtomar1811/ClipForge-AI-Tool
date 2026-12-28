import { useCancelJob, type Job } from '@/api/jobs'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'

/** Work in the background, with its progress and a button to stop it. */
export function JobProgress({ job, label }: { job: Job; label: string }) {
  const cancel = useCancelJob()
  const percent = Math.round(job.progress * 100)
  const isStopping = cancel.isPending || job.cancel_requested
  return (
    <div className="flex items-center gap-4 rounded-xl border bg-card p-4 text-sm">
      <output className="block flex-1 space-y-2">
        <span className="flex justify-between gap-4">
          <span>{job.message}</span>
          <span className="text-muted-foreground tabular-nums">{percent}%</span>
        </span>
        <Progress value={percent} aria-label={label} />
      </output>
      <Button
        size="sm"
        variant="outline"
        disabled={isStopping}
        onClick={() => cancel.mutate(job.id)}
      >
        {isStopping ? 'Stopping' : 'Cancel'}
      </Button>
    </div>
  )
}
