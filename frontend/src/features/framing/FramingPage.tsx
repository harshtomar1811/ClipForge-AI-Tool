import {
  ArrowLeftIcon,
  DownloadIcon,
  FilmIcon,
  FrameIcon,
  PauseIcon,
  PencilIcon,
  PlayIcon,
  RefreshCwIcon,
} from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, useParams } from 'react-router'

import { ApiError } from '@/api/client'
import {
  CHECK_VIDEO_STAGE,
  checkVideoUrl,
  FRAMING_STAGE,
  useChangePart,
  useCrop,
  useFrameClip,
  useMakeCheckVideo,
  useRefreshCrops,
  type Crop,
} from '@/api/framing'
import { useClips } from '@/api/highlights'
import { isActive, type Job } from '@/api/jobs'
import { mediaUrl, useProject, type ProjectDetail } from '@/api/projects'
import { exportUrl } from '@/api/transcripts'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { JobProgress } from '@/components/JobProgress'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { partAt } from '@/features/framing/geometry'
import { PartEditor } from '@/features/framing/PartEditor'
import { Timeline } from '@/features/framing/Timeline'
import { useStage } from '@/features/framing/useStage'
import { filled } from '@/lib/filled'
import { formatDate, formatDuration } from '@/lib/format'

/** The vertical frame of one clip: what ClipForge chose, and how to change it. */
export function FramingPage() {
  const { projectId = '', clipId = '' } = useParams()
  const project = useProject(projectId)
  const clips = useClips(projectId)
  const crop = useCrop(clipId)
  const frame = useFrameClip()
  const refresh = useRefreshCrops()

  // Exports of the same clip have their own page.
  const jobs =
    project.data?.jobs.filter(
      (job) => job.clip_id === clipId && [FRAMING_STAGE, CHECK_VIDEO_STAGE].includes(job.stage),
    ) ?? []
  const working = jobs.find(isActive)
  const wasWorking = useRef(false)
  useEffect(() => {
    if (wasWorking.current && !working) void refresh()
    wasWorking.current = working !== undefined
  }, [working, refresh])

  const isNotFramed = crop.error instanceof ApiError && crop.error.code === 'not_framed'
  const error = project.error ?? (isNotFramed ? null : crop.error)
  if (error && !crop.data) return <ErrorNotice error={error} />
  if (!project.data || crop.isLoading) return <Skeleton className="h-96 rounded-xl" />

  const title = crop.data?.title ?? clips.data?.find((clip) => clip.id === clipId)?.title ?? 'Clip'
  const failed = jobs.find((job) => job.status === 'failed')
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <Link
          to={`/clips/${projectId}?view=accepted`}
          className="inline-flex items-center gap-2 rounded-sm text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeftIcon aria-hidden className="size-4" />
          Accepted clips
        </Link>
        <PageHeader title={title}>
          {crop.data && (
            <>
              <Button
                size="sm"
                variant="outline"
                disabled={working !== undefined || frame.isPending}
                onClick={() => frame.mutate(clipId)}
              >
                <RefreshCwIcon />
                Frame again
              </Button>
              <Button asChild size="sm">
                <Link to={`/clips/${projectId}/${clipId}/edit`}>
                  <PencilIcon />
                  Open the editor
                </Link>
              </Button>
            </>
          )}
        </PageHeader>
      </div>
      {working && <JobProgress job={working} label="Progress of the vertical frame" />}
      {!working && failed?.error_message && <ErrorNotice error={new Error(failed.error_message)} />}
      {frame.error && <ErrorNotice error={frame.error} />}
      {crop.data ? (
        <Stage
          key={crop.data.created_at}
          project={project.data}
          crop={crop.data}
          isWorking={working !== undefined}
          videoJob={jobs.find((job) => job.stage === CHECK_VIDEO_STAGE)}
        />
      ) : (
        !(working?.stage === FRAMING_STAGE) && (
          <EmptyState
            icon={FrameIcon}
            title="No vertical frame yet"
            text="ClipForge looks for faces, finds out who speaks, and plans a vertical window that follows them."
          >
            <Button disabled={frame.isPending} onClick={() => frame.mutate(clipId)}>
              Frame this clip
            </Button>
          </EmptyState>
        )
      )}
    </div>
  )
}

function Stage({
  project,
  crop,
  isWorking,
  videoJob,
}: {
  project: ProjectDetail
  crop: Crop
  isWorking: boolean
  videoJob: Job | undefined
}) {
  const stage = useStage(crop)
  const change = useChangePart(crop.clip_id)
  const part = partAt(crop.parts, stage.time)
  const number = part ? crop.parts.indexOf(part) + 1 : 0
  const unclear = crop.parts.filter((item) => item.needs_check)
  const { setDraft } = stage

  // The new parts have arrived, so the layout that was tried out is no longer needed.
  useEffect(() => setDraft(null), [crop, setDraft])

  const select = (partId: string) => {
    const chosen = crop.parts.find((item) => item.id === partId)
    // A little inside. The first picture at the border could still be the one before.
    if (chosen) stage.jump(chosen.start_ms + 20)
  }

  return (
    <div className="space-y-6">
      {unclear.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm">
          <p>
            {unclear.length === 1
              ? 'ClipForge was not sure about one part.'
              : `ClipForge was not sure about ${unclear.length} parts.`}{' '}
            <span className="text-muted-foreground">
              Look at it, then choose a layout or mark it as right.
            </span>
          </p>
          <Button size="sm" variant="outline" onClick={() => select(unclear[0]!.id)}>
            Show it
          </Button>
        </div>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_16rem] xl:grid-cols-[minmax(0,1fr)_19rem]">
        <div className="min-w-0 space-y-4">
          <div
            className="relative overflow-hidden rounded-xl border bg-screen"
            style={{ aspectRatio: `${crop.width} / ${crop.height}`, maxHeight: '60dvh' }}
          >
            <video
              ref={stage.video}
              src={`${mediaUrl(project.preview_id!)}#t=${crop.start_ms / 1000}`}
              preload="auto"
              playsInline
              aria-label={`The original picture of ${crop.title}`}
              className="absolute inset-0 size-full"
              onPlay={() => stage.setIsPlaying(true)}
              onPause={() => stage.setIsPlaying(false)}
            >
              <track
                kind="captions"
                label="Transcript"
                src={project.has_transcript ? exportUrl(project.id, 'vtt') : undefined}
              />
            </video>
            <canvas ref={stage.overlay} aria-hidden className="absolute inset-0 size-full" />
          </div>
          <div className="flex items-center gap-4">
            <Button
              size="icon"
              aria-label={stage.isPlaying ? 'Pause' : 'Play'}
              onClick={stage.toggle}
            >
              {stage.isPlaying ? <PauseIcon /> : <PlayIcon />}
            </Button>
            <input
              type="range"
              aria-label="Position in the clip"
              aria-valuetext={formatDuration(stage.time - crop.start_ms)}
              min={crop.start_ms}
              max={crop.end_ms}
              step={40}
              value={stage.time}
              style={filled(stage.time, crop.start_ms, crop.end_ms)}
              onChange={(event) => stage.jump(Number(event.target.value))}
              className="min-w-0 flex-1 cursor-pointer"
            />
            <span className="text-sm text-muted-foreground tabular-nums">
              {formatDuration(Math.max(0, stage.time - crop.start_ms))} /{' '}
              {formatDuration(crop.end_ms - crop.start_ms)}
            </span>
          </div>
          <Timeline crop={crop} time={stage.time} selected={part?.id} onSelect={select} />
          {change.error && <ErrorNotice error={change.error} />}
          {part && (
            <PartEditor
              crop={crop}
              part={part}
              number={number}
              time={stage.time}
              isBusy={change.isPending || isWorking}
              onChange={(action) => {
                stage.video.current?.pause()
                change.mutate(action)
              }}
              onTry={stage.setDraft}
            />
          )}
        </div>

        <aside className="space-y-6 max-lg:order-first max-lg:grid max-lg:grid-cols-[minmax(0,12rem)_minmax(0,1fr)] max-lg:items-start max-lg:gap-4 max-lg:space-y-0">
          <canvas ref={stage.vertical} className="aspect-9/16 w-full rounded-xl border bg-screen">
            The vertical picture
          </canvas>
          <div className="space-y-6">
            <CheckVideo crop={crop} job={videoJob} isWorking={isWorking} />
            <HowItWasMade crop={crop} />
          </div>
        </aside>
      </div>
    </div>
  )
}

function CheckVideo({
  crop,
  job,
  isWorking,
}: {
  crop: Crop
  job: Job | undefined
  isWorking: boolean
}) {
  const make = useMakeCheckVideo(crop.clip_id)
  const isDrawing = job !== undefined && isActive(job)
  return (
    <Card aria-label="Check video" className="space-y-3 text-sm">
      <CardTitle>Check video</CardTitle>
      <p className="text-muted-foreground">
        A video with everything ClipForge saw: the boxes, the window, and who speaks.
      </p>
      {make.error && <ErrorNotice error={make.error} />}
      <div className="flex flex-wrap gap-2">
        {crop.check_video_at && !isDrawing && (
          <Button asChild size="sm" variant="outline">
            <a href={checkVideoUrl(crop.clip_id)} target="_blank" rel="noreferrer">
              <DownloadIcon />
              Open
            </a>
          </Button>
        )}
        <Button
          size="sm"
          variant="outline"
          disabled={isWorking || make.isPending}
          onClick={() => make.mutate()}
        >
          <FilmIcon />
          {crop.check_video_at ? 'Draw again' : 'Draw it'}
        </Button>
      </div>
    </Card>
  )
}

function HowItWasMade({ crop }: { crop: Crop }) {
  const { report } = crop
  return (
    <Card aria-label="How it was made" className="space-y-3 text-sm">
      <CardTitle>How it was made</CardTitle>
      <p className="text-muted-foreground">
        {formatDate(crop.created_at)}. {crop.shots.length}{' '}
        {crop.shots.length === 1 ? 'shot' : 'shots'}, {crop.people.length}{' '}
        {crop.people.length === 1 ? 'face' : 'faces'}.
      </p>
      <p className="text-muted-foreground">
        {report.model}. {report.device}, took {formatDuration(report.seconds * 1000)}
        {report.gpu_memory_mb != null &&
          `, ${(report.gpu_memory_mb / 1024).toFixed(1)} GB of graphics memory`}
        .
      </p>
      {report.notes?.map((note) => (
        <p key={note} className="text-warning">
          {note}
        </p>
      ))}
    </Card>
  )
}
