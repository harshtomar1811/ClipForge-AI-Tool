import { PlayIcon, SquareIcon } from 'lucide-react'
import { useId, useState } from 'react'

import {
  isActive,
  useCancelJob,
  useSelfTests,
  useStartSelfTest,
  type Job,
  type JobQueue,
} from '@/api/jobs'
import { ErrorNotice } from '@/components/ErrorNotice'
import { JobStatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card, CardDescription, CardTitle } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'

const WORKERS: { value: JobQueue; label: string }[] = [
  { value: 'cpu', label: 'CPU worker' },
  { value: 'gpu', label: 'GPU worker' },
]

/** Sends a small real job through the queue, to prove that background work runs. */
export function SelfTestCard() {
  const [queue, setQueue] = useState<JobQueue>('cpu')
  const groupName = useId()
  const jobs = useSelfTests()
  const start = useStartSelfTest()

  return (
    <Card aria-label="Self-test" className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-xl space-y-1">
          <CardTitle>Self-test</CardTitle>
          <CardDescription>
            Runs a 10-second job that counts to 100. It uses the same queue, worker and progress
            reporting that video processing will use.
          </CardDescription>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <fieldset className="flex rounded-md border border-input p-1">
            <legend className="sr-only">Which worker to test</legend>
            {WORKERS.map(({ value, label }) => (
              <label
                key={value}
                className="cursor-pointer rounded-sm px-3 py-1.5 text-sm text-muted-foreground transition-colors has-checked:bg-accent has-checked:text-accent-foreground has-focus-visible:outline-2 has-focus-visible:outline-ring"
              >
                <input
                  type="radio"
                  className="sr-only"
                  name={groupName}
                  value={value}
                  checked={queue === value}
                  onChange={() => setQueue(value)}
                />
                {label}
              </label>
            ))}
          </fieldset>
          <Button onClick={() => start.mutate(queue)} disabled={start.isPending}>
            <PlayIcon />
            Run self-test
          </Button>
        </div>
      </div>

      {start.error && <ErrorNotice error={start.error} />}

      {jobs.data &&
        (jobs.data.items.length === 0 ? (
          <p className="rounded-lg border border-dashed border-input p-6 text-center text-sm text-muted-foreground">
            No self-tests yet. Run one to see it here.
          </p>
        ) : (
          <ul aria-label="Recent self-tests" className="divide-y rounded-lg border">
            {jobs.data.items.map((job) => (
              <JobRow key={job.id} job={job} />
            ))}
          </ul>
        ))}
    </Card>
  )
}

function describe(job: Job) {
  const attempt = job.attempt > 1 ? ` · attempt ${job.attempt} of ${job.max_attempts}` : ''
  return `${job.queue.toUpperCase()} worker · ${new Date(job.created_at).toLocaleTimeString()}${attempt}`
}

function JobRow({ job }: { job: Job }) {
  const cancel = useCancelJob()
  const percent = Math.round(job.progress * 100)
  const stopping = job.cancel_requested || cancel.isPending

  return (
    <li className="space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium">Self-test</p>
          <p className="text-xs text-muted-foreground">{describe(job)}</p>
        </div>
        <JobStatusBadge status={job.status} />
        {isActive(job) && (
          <Button
            variant="destructive"
            size="sm"
            disabled={stopping}
            onClick={() => cancel.mutate(job.id)}
          >
            <SquareIcon />
            {stopping ? 'Stopping' : 'Cancel'}
          </Button>
        )}
      </div>

      {isActive(job) && (
        <div className="space-y-1.5">
          <Progress value={percent} aria-label="Self-test progress" />
          <div className="flex justify-between text-xs text-muted-foreground">
            <span>{job.message}</span>
            <span className="tabular-nums">{percent}%</span>
          </div>
        </div>
      )}
      {job.status === 'failed' && job.error_message && (
        <p className="text-sm text-muted-foreground">{job.error_message}</p>
      )}
      {cancel.error && <ErrorNotice error={cancel.error} />}
    </li>
  )
}
