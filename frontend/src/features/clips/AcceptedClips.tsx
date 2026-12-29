import {
  CheckIcon,
  CropIcon,
  DownloadIcon,
  EllipsisVerticalIcon,
  PencilIcon,
  PlayIcon,
  SendIcon,
  Trash2Icon,
  TriangleAlertIcon,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'

import { FRAMING_STAGE, useFrameAllClips, useFrameClip, useRefreshCrops } from '@/api/framing'
import {
  isRunning,
  renderUrl,
  useRenderMany,
  useRenders,
  type BatchAnswer,
  type Render,
} from '@/api/exports'
import type { Clip, Decision } from '@/api/highlights'
import { isActive, type Job } from '@/api/jobs'
import type { ProjectDetail } from '@/api/projects'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Menu, MenuContent, MenuItem, MenuTrigger } from '@/components/ui/menu'
import { Progress } from '@/components/ui/progress'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

/** The clips you want to publish, as pictures, and what is still missing for each. */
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

  const renders = useRenders(project.id, clips.length > 0).data ?? []
  const exportMany = useRenderMany()
  const [chosen, setChosen] = useState<string[]>([])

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
  const unfinished = clips.filter(
    (clip) =>
      clip.is_framed &&
      !renders.some(
        (render) =>
          render.clip_id === clip.id && (isRunning(render) || render.status === 'completed'),
      ),
  )
  const selected = clips.filter((clip) => clip.is_framed && chosen.includes(clip.id))
  const toExport = selected.length > 0 ? selected : unfinished
  return (
    <div className="space-y-4">
      {(waiting.length > 1 || toExport.length > 1 || selected.length > 0) && (
        <div className="flex flex-wrap items-center gap-3">
          {waiting.length > 1 && (
            <Button size="sm" disabled={frameAll.isPending} onClick={() => frameAll.mutate()}>
              <CropIcon />
              Frame all {waiting.length} clips
            </Button>
          )}
          {(toExport.length > 1 || selected.length > 0) && (
            <Button
              size="sm"
              variant={waiting.length > 1 ? 'outline' : 'default'}
              disabled={exportMany.isPending}
              onClick={() =>
                exportMany.mutate(
                  toExport.map((clip) => clip.id),
                  { onSuccess: () => setChosen([]) },
                )
              }
            >
              <DownloadIcon />
              {selected.length > 0
                ? `Export ${selected.length} chosen`
                : `Export all ${unfinished.length} framed clips`}
            </Button>
          )}
          {selected.length > 0 && (
            <Button size="sm" variant="ghost" onClick={() => setChosen([])}>
              Choose none
            </Button>
          )}
        </div>
      )}
      {frameAll.error && <ErrorNotice error={frameAll.error} />}
      {exportMany.error && <ErrorNotice error={exportMany.error} />}
      <Problems answer={exportMany.data} clips={clips} />
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(10.5rem,1fr))] gap-4">
        {clips.map((clip) => (
          <ClipCard
            key={clip.id}
            projectId={project.id}
            clip={clip}
            job={jobs.get(clip.id)}
            render={renders.find((render) => render.clip_id === clip.id)}
            isPlaying={playing === clip.id}
            isBusy={isBusy}
            isChosen={chosen.includes(clip.id)}
            onChoose={(isChosen) =>
              setChosen((old) =>
                isChosen ? [...old, clip.id] : old.filter((other) => other !== clip.id),
              )
            }
            onPlay={() => onPlay(clip)}
            onRemove={
              clip.candidate_id
                ? () => onDecide({ action: 'restore', candidateId: clip.candidate_id! })
                : undefined
            }
          />
        ))}
      </ul>
    </div>
  )
}

function ClipCard({
  projectId,
  clip,
  job,
  render,
  isPlaying,
  isBusy,
  isChosen,
  onChoose,
  onPlay,
  onRemove,
}: {
  projectId: string
  clip: Clip
  job: Job | undefined
  /** The newest export. */
  render: Render | undefined
  isPlaying: boolean
  isBusy: boolean
  isChosen: boolean
  onChoose: (isChosen: boolean) => void
  onPlay: () => void
  onRemove: (() => void) | undefined
}) {
  const frame = useFrameClip()
  const isFraming = job !== undefined && isActive(job)
  const [isAsking, setIsAsking] = useState(false)
  const details = `/clips/${projectId}/${clip.id}`
  return (
    <li
      className={cn(
        'relative flex flex-col overflow-hidden rounded-xl border bg-card',
        (isPlaying || isChosen) && 'border-ring',
      )}
    >
      <div className="relative aspect-9/16 overflow-hidden bg-muted">
        <img
          src={clip.picture}
          alt=""
          loading="lazy"
          className={cn('size-full object-cover', !clip.is_framed && 'opacity-50')}
        />
        {clip.is_framed && (
          <label className="absolute top-2 left-2 grid size-8 cursor-pointer place-items-center rounded-md bg-background/70">
            <input
              type="checkbox"
              aria-label={`Choose ${clip.title}`}
              className="size-4 accent-primary"
              checked={isChosen}
              onChange={(event) => onChoose(event.target.checked)}
            />
          </label>
        )}
        <div className="absolute top-2 right-2">
          <Menu>
            <MenuTrigger asChild>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`More for ${clip.title}`}
                className="size-8 bg-background/70"
              >
                <EllipsisVerticalIcon />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem onSelect={onPlay}>
                <PlayIcon />
                Play it in the video
              </MenuItem>
              <MenuItem asChild>
                <Link to={details}>
                  <CropIcon />
                  Vertical frame
                </Link>
              </MenuItem>
              {render?.status === 'completed' && (
                <MenuItem asChild>
                  <Link to={`/posts/new?render=${render.id}`}>
                    <SendIcon />
                    Post it
                  </Link>
                </MenuItem>
              )}
              {onRemove && (
                <MenuItem
                  disabled={isBusy}
                  onSelect={() => (clip.is_edited ? setIsAsking(true) : onRemove())}
                >
                  <Trash2Icon />
                  Remove
                </MenuItem>
              )}
            </MenuContent>
          </Menu>
        </div>
        <div className="absolute inset-x-2 bottom-2 flex flex-wrap items-end justify-between gap-1">
          <State clip={clip} render={render} />
          <span className="rounded-sm bg-background/80 px-1.5 py-0.5 text-xs tabular-nums">
            {formatDuration(clip.end_ms - clip.start_ms)}
          </span>
        </div>
      </div>
      <div className="flex flex-1 flex-col gap-3 p-3">
        <p className="line-clamp-2 text-sm font-medium wrap-anywhere">{clip.title}</p>
        <div className="mt-auto space-y-2">
          {isAsking && onRemove ? (
            <div role="alert" className="space-y-2 text-xs">
              <p>Your changes in the editor will be lost.</p>
              <div className="flex gap-2">
                <Button size="sm" variant="destructive" disabled={isBusy} onClick={onRemove}>
                  Remove
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setIsAsking(false)}>
                  Keep it
                </Button>
              </div>
            </div>
          ) : isFraming ? (
            <Work label={`Framing ${clip.title}`} work={job} />
          ) : render && isRunning(render) ? (
            <Work label={`Exporting ${clip.title}`} work={render} />
          ) : clip.is_framed ? (
            <div className="flex gap-2">
              <Button asChild size="sm" className="flex-1">
                <Link to={`${details}/edit`} aria-label={`Edit ${clip.title}`}>
                  <PencilIcon />
                  Edit
                </Link>
              </Button>
              {render?.status === 'completed' && (
                <Button asChild size="sm" variant="outline">
                  <a
                    href={renderUrl(render.id, { download: true })}
                    aria-label={`Download ${clip.title}`}
                  >
                    <DownloadIcon />
                  </a>
                </Button>
              )}
            </div>
          ) : (
            <Button
              size="sm"
              variant="outline"
              className="w-full"
              disabled={frame.isPending}
              aria-label={`Frame ${clip.title}`}
              onClick={() => frame.mutate(clip.id)}
            >
              <CropIcon />
              {job?.status === 'failed' ? 'Try framing again' : 'Frame'}
            </Button>
          )}
        </div>
      </div>
    </li>
  )
}

/** One word about how far this clip is. */
function State({ clip, render }: { clip: Clip; render: Render | undefined }) {
  if (render?.status === 'completed') {
    return (
      <Badge variant="success" className="bg-background/80">
        <CheckIcon />
        Exported
      </Badge>
    )
  }
  if (clip.parts_to_check > 0) {
    return (
      <Badge variant="warning" className="bg-background/80">
        <TriangleAlertIcon />
        {clip.parts_to_check} to check
      </Badge>
    )
  }
  return <span />
}

function Work({ label, work }: { label: string; work: { message: string; progress: number } }) {
  return (
    <output className="block w-full space-y-1.5 text-xs text-muted-foreground">
      <span className="block truncate">{work.message || 'Waiting'}</span>
      <Progress value={Math.round(work.progress * 100)} aria-label={label} />
    </output>
  )
}

/** Clips that could not be exported. The others go on. */
function Problems({ answer, clips }: { answer: BatchAnswer | undefined; clips: Clip[] }) {
  if (!answer?.problems.length) return null
  return (
    <ul className="space-y-1 rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm">
      {answer.problems.map((problem) => (
        <li key={problem.clip_id}>
          <span className="font-medium">
            {clips.find((clip) => clip.id === problem.clip_id)?.title}:
          </span>{' '}
          {problem.message}
        </li>
      ))}
    </ul>
  )
}
