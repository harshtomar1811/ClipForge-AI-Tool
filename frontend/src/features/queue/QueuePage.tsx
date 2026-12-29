import { ListVideoIcon, RotateCcwIcon, SquareIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { isActive, useCancelJob, useProjectJobs, useRetryJob, type Job } from '@/api/jobs'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { SegmentedControl } from '@/components/SegmentedControl'
import { JobStatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDate, formatDuration } from '@/lib/format'
import { useNow } from '@/lib/useNow'

type View = 'active' | 'stopped' | 'completed'

const VIEWS: { value: View; label: string }[] = [
  { value: 'active', label: 'In progress' },
  { value: 'stopped', label: 'Stopped' },
  { value: 'completed', label: 'Completed' },
]

const STATUSES: Record<View, Job['status'][]> = {
  active: ['pending', 'processing'],
  stopped: ['failed', 'cancelled'],
  completed: ['completed'],
}

const EMPTY: Record<View, { title: string; text: string }> = {
  active: { title: 'Nothing is running', text: 'Steps appear here as soon as you add a video.' },
  stopped: { title: 'No problems', text: 'Failed and cancelled steps appear here.' },
  completed: { title: 'Nothing finished yet', text: 'Finished steps appear here.' },
}

/** Running steps first, then the waiting ones in the order in which they will start. */
function inWorkingOrder(jobs: Job[]) {
  const rank = (job: Job) => (job.status === 'processing' ? 0 : 1)
  return jobs.toReversed().sort((a, b) => rank(a) - rank(b))
}

export function QueuePage() {
  const [view, setView] = useState<View>('active')
  const jobs = useProjectJobs(STATUSES[view])
  const items = jobs.data?.items ?? []

  return (
    <div className="space-y-6">
      <PageHeader title="Processing queue" description="Each video is prepared in several steps.">
        <SegmentedControl
          label="Which steps to show"
          options={VIEWS}
          value={view}
          onChange={setView}
        />
      </PageHeader>

      {jobs.error && <ErrorNotice error={jobs.error} />}
      {jobs.isPending && <Skeleton className="h-40 rounded-xl" />}
      {jobs.data &&
        (items.length === 0 ? (
          <EmptyState icon={ListVideoIcon} {...EMPTY[view]} />
        ) : (
          <ul aria-label="Steps" className="divide-y rounded-xl border bg-card">
            {(view === 'active' ? inWorkingOrder(items) : items).map((job) => (
              <JobRow key={job.id} job={job} />
            ))}
          </ul>
        ))}
      {jobs.data && jobs.data.total > items.length && (
        <p className="text-center text-sm text-muted-foreground">
          The newest {items.length} of {jobs.data.total} steps are shown.
        </p>
      )}
    </div>
  )
}

// Which line it stands in. AI models wait for the graphics card even if they then have to
// run on the processor.
const WORKERS: Record<Job['queue'], string> = { gpu: 'GPU worker', cpu: 'CPU worker' }

/** How long it waits, works, or has worked. */
function useTimeSpent(job: Job) {
  const now = useNow(isActive(job))
  const since = (start: string, end: number) => formatDuration(end - new Date(start).getTime())
  if (job.status === 'pending' || !job.started_at) {
    return isActive(job) ? `Waiting for ${since(job.created_at, now)}` : 'Never started'
  }
  if (isActive(job)) return `Working for ${since(job.started_at, now)}`
  const end = new Date(job.finished_at ?? job.started_at).getTime()
  return `${job.status === 'completed' ? 'Took' : 'Stopped after'} ${since(job.started_at, end)}`
}

function JobRow({ job }: { job: Job }) {
  const cancel = useCancelJob()
  const retry = useRetryJob()
  const time = useTimeSpent(job)
  const percent = Math.round(job.progress * 100)
  const isStopping = job.cancel_requested || cancel.isPending
  const error = cancel.error ?? retry.error

  return (
    <li className="space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-56">
          <p className="truncate text-sm font-medium">
            {job.label}
            <span className="text-muted-foreground"> for </span>
            <Link to={`/projects/${job.project_id}`} className="text-primary-text hover:underline">
              {job.project_title}
            </Link>
          </p>
          <p className="text-xs text-muted-foreground tabular-nums">
            {time}, {WORKERS[job.queue]}
            {job.finished_at && `, ${formatDate(job.finished_at)}`}
            {job.attempt > 1 && `, attempt ${job.attempt} of ${job.max_attempts}`}
          </p>
        </div>
        <JobStatusBadge status={job.status} />
        {isActive(job) && (
          <Button
            variant="destructive"
            size="sm"
            disabled={isStopping}
            onClick={() => cancel.mutate(job.id)}
          >
            <SquareIcon />
            {isStopping ? 'Stopping' : 'Cancel'}
          </Button>
        )}
        {(job.status === 'failed' || job.status === 'cancelled') && (
          <Button
            variant="outline"
            size="sm"
            disabled={retry.isPending}
            onClick={() => retry.mutate(job.id)}
          >
            <RotateCcwIcon />
            Try again
          </Button>
        )}
      </div>

      {isActive(job) && (
        <div className="space-y-1.5">
          <Progress value={percent} aria-label={`Progress: ${job.label}`} />
          <div className="flex justify-between gap-4 text-xs text-muted-foreground">
            <span>{job.message}</span>
            <span className="tabular-nums">{percent}%</span>
          </div>
        </div>
      )}
      {job.error_message && job.status !== 'completed' && (
        <div className="space-y-2 text-sm text-muted-foreground">
          <p>{job.error_message}</p>
          <details className="text-xs">
            <summary className="w-fit cursor-pointer rounded-sm hover:text-foreground">
              Details for a closer look
            </summary>
            <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
              <dt>Kind of problem</dt>
              <dd className="font-mono">{job.error_code ?? 'unknown'}</dd>
              <dt>Attempts</dt>
              <dd>
                {job.attempt} of {job.max_attempts}
              </dd>
              <dt>Number of the job</dt>
              <dd className="font-mono break-all">{job.id}</dd>
              <dt>Where to look</dt>
              <dd>
                Search for this number in the files of the folder{' '}
                <code className="font-mono">logs</code> in your ClipForge data folder.
              </dd>
            </dl>
          </details>
        </div>
      )}
      {error && <ErrorNotice error={error} />}
    </li>
  )
}
