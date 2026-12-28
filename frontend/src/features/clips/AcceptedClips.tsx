import { CropIcon, PlayIcon, TriangleAlertIcon } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link } from 'react-router'

import { FRAMING_STAGE, useFrameAllClips, useFrameClip, useRefreshCrops } from '@/api/framing'
import type { Clip, Decision } from '@/api/highlights'
import { isActive, type Job } from '@/api/jobs'
import type { ProjectDetail } from '@/api/projects'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { formatDuration } from '@/lib/format'

/** The clips you want to publish, and whether their vertical frame is ready. */
export function AcceptedClips({
  project,
  clips,
  playing,
  isBusy,
  onPlay,
  onDecide,
}: {
  project: ProjectDetail
  clips: Clip[]
  playing: string | null
  isBusy: boolean
  onPlay: (clip: Clip) => void
  onDecide: (decision: Decision) => void
}) {
  const frameAll = useFrameAllClips(project.id)
  const refresh = useRefreshCrops()
  const jobs = new Map(
    project.jobs.filter((job) => job.stage === FRAMING_STAGE).map((job) => [job.clip_id, job]),
  )
  const active = [...jobs.values()].filter(isActive).length
  const before = useRef(active)
  useEffect(() => {
    // Another clip is ready.
    if (active < before.current) void refresh()
    before.current = active
  }, [active, refresh])

  if (clips.length === 0) {
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        Accept a suggestion to keep it. Then ClipForge can frame it for a vertical screen.
      </p>
    )
  }
  const waiting = clips.filter((clip) => {
    const job = jobs.get(clip.id)
    return !clip.is_framed && !(job && isActive(job))
  })
  return (
    <div className="space-y-4">
      {waiting.length > 1 && (
        <Button size="sm" disabled={frameAll.isPending} onClick={() => frameAll.mutate()}>
          <CropIcon />
          Frame all {waiting.length} clips
        </Button>
      )}
      {frameAll.error && <ErrorNotice error={frameAll.error} />}
      <ul className="space-y-2">
        {clips.map((clip) => (
          <li
            key={clip.id}
            className="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-4"
          >
            <Button
              size="icon"
              variant="outline"
              aria-label={`Play ${clip.title}`}
              aria-pressed={playing === clip.id}
              onClick={() => onPlay(clip)}
            >
              <PlayIcon />
            </Button>
            <div className="min-w-48 flex-1">
              <p className="text-sm font-medium wrap-anywhere">{clip.title}</p>
              <p className="text-xs text-muted-foreground tabular-nums">
                {formatDuration(clip.start_ms)} to {formatDuration(clip.end_ms)},{' '}
                {Math.round((clip.end_ms - clip.start_ms) / 1000)} seconds
              </p>
            </div>
            <Frame projectId={project.id} clip={clip} job={jobs.get(clip.id)} />
            {clip.candidate_id && (
              <Button
                size="sm"
                variant="ghost"
                disabled={isBusy}
                onClick={() => onDecide({ action: 'restore', candidateId: clip.candidate_id! })}
              >
                Remove
              </Button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

function Frame({ projectId, clip, job }: { projectId: string; clip: Clip; job: Job | undefined }) {
  const frame = useFrameClip()
  if (job && isActive(job)) {
    const percent = Math.round(job.progress * 100)
    return (
      <output className="block w-40 space-y-1.5 text-xs text-muted-foreground">
        <span className="block truncate">{job.message}</span>
        <Progress value={percent} aria-label={`Framing ${clip.title}`} />
      </output>
    )
  }
  if (!clip.is_framed) {
    return (
      <Button
        size="sm"
        variant="outline"
        disabled={frame.isPending}
        aria-label={`Frame ${clip.title}`}
        onClick={() => frame.mutate(clip.id)}
      >
        <CropIcon />
        {job?.status === 'failed' ? 'Try framing again' : 'Frame'}
      </Button>
    )
  }
  return (
    <>
      {clip.parts_to_check > 0 && (
        <Badge variant="warning">
          <TriangleAlertIcon />
          {clip.parts_to_check} to check
        </Badge>
      )}
      <Button asChild size="sm" variant="outline">
        <Link to={`/clips/${projectId}/${clip.id}`} aria-label={`Vertical frame of ${clip.title}`}>
          <CropIcon />
          Vertical frame
        </Link>
      </Button>
    </>
  )
}
