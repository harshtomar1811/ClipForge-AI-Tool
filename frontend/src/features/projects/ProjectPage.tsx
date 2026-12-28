import {
  DownloadIcon,
  FilmIcon,
  RotateCcwIcon,
  ScissorsIcon,
  SquareIcon,
  TextIcon,
  Trash2Icon,
} from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router'

import {
  mediaUrl,
  useCancelProject,
  useDeleteProject,
  usePrepareProject,
  useProject,
  type Asset,
  type ProjectDetail,
  type ProjectStep,
} from '@/api/projects'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorNotice } from '@/components/ErrorNotice'
import { JobStatusBadge, ProjectStatusBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { VideoPlayer } from '@/components/VideoPlayer'
import { ProjectTitle } from '@/features/projects/ProjectTitle'
import { TranscribeDialog } from '@/features/transcript/TranscribeDialog'
import { formatBytes, formatDate, formatDuration } from '@/lib/format'

export function ProjectPage() {
  const { projectId = '' } = useParams()
  const project = useProject(projectId)

  if (project.data) return <ProjectView project={project.data} loadError={project.error} />
  if (project.error) {
    return (
      <ErrorNotice
        error={project.error}
        action={
          <Button asChild size="sm" variant="outline">
            <Link to="/projects">All projects</Link>
          </Button>
        }
      />
    )
  }
  return (
    <div className="space-y-6">
      <Skeleton className="h-9 w-72" />
      <Skeleton className="aspect-video w-full rounded-xl" />
    </div>
  )
}

function ProjectView({ project, loadError }: { project: ProjectDetail; loadError: Error | null }) {
  const navigate = useNavigate()
  const prepare = usePrepareProject(project.id)
  const cancel = useCancelProject(project.id)
  const remove = useDeleteProject()
  const error = loadError ?? prepare.error ?? cancel.error ?? remove.error
  const isStopping = cancel.isPending || project.jobs.some((job) => job.cancel_requested)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1 basis-72 space-y-2">
          <ProjectTitle project={project} />
          <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
            <ProjectStatusBadge status={project.status} />
            <span>Added {formatDate(project.created_at)}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-3">
          {project.has_transcript && (
            <Button asChild>
              <Link to={`/projects/${project.id}/transcript`}>
                <TextIcon />
                Open transcript
              </Link>
            </Button>
          )}
          {project.has_transcript && (
            <Button asChild variant="outline">
              <Link to={`/clips/${project.id}`}>
                <ScissorsIcon />
                Find clips
              </Link>
            </Button>
          )}
          {project.status === 'processing' ? (
            <Button
              variant="outline"
              disabled={isStopping}
              onClick={() => cancel.mutate(undefined)}
            >
              <SquareIcon />
              {isStopping ? 'Stopping' : 'Cancel'}
            </Button>
          ) : (
            <Button
              variant={project.status === 'ready' ? 'outline' : 'default'}
              disabled={prepare.isPending}
              onClick={() => prepare.mutate(undefined)}
            >
              <RotateCcwIcon />
              {project.status === 'ready' ? 'Check files' : 'Try again'}
            </Button>
          )}
          <ConfirmDialog
            title="Delete this project?"
            text={`"${project.title}" and all its files in the ClipForge data folder will be deleted, also the finished exports. This cannot be undone.${project.source_type === 'upload' ? ' The file you added stays where it is.' : ''}`}
            action="Delete project"
            onConfirm={() => remove.mutate(project.id, { onSuccess: () => navigate('/projects') })}
          >
            <Button variant="outline" disabled={remove.isPending}>
              <Trash2Icon />
              Delete
            </Button>
          </ConfirmDialog>
        </div>
      </div>

      {error && <ErrorNotice error={error} />}
      {project.status === 'failed' && project.error_message && (
        <ErrorNotice error={new Error(project.error_message)} />
      )}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Player project={project} />
        <div className="space-y-6">
          <Steps steps={project.steps} />
          {project.language === null && <OldProject project={project} />}
        </div>
      </div>
      <div className="grid items-start gap-6 md:grid-cols-2">
        <Facts project={project} />
        <Files assets={project.assets} />
      </div>
    </div>
  )
}

function Player({ project }: { project: ProjectDetail }) {
  const poster = project.thumbnail_id ? mediaUrl(project.thumbnail_id) : undefined
  if (project.preview_id) {
    return (
      <VideoPlayer project={project} previewId={project.preview_id} className="max-h-[70dvh]" />
    )
  }
  return (
    <div className="relative grid aspect-video w-full place-items-center overflow-hidden rounded-xl border bg-card">
      {poster && (
        <img src={poster} alt="" className="absolute inset-0 size-full object-contain opacity-30" />
      )}
      <div className="relative flex flex-col items-center gap-3 p-6 text-center text-sm">
        <FilmIcon aria-hidden className="size-8 text-muted-foreground" />
        <p>
          {project.status === 'processing'
            ? 'The player appears here when the preview is ready.'
            : 'There is no preview yet.'}
        </p>
      </div>
    </div>
  )
}

function Steps({ steps }: { steps: ProjectStep[] }) {
  return (
    <Card aria-label="Preparation" className="space-y-4">
      <CardTitle>Preparation</CardTitle>
      <ol className="space-y-4">
        {steps.map((step) => (
          <li key={step.stage} className="space-y-2">
            <div className="flex items-center justify-between gap-3">
              <span className="min-w-0 text-sm">{step.label}</span>
              {step.status ? <JobStatusBadge status={step.status} /> : <Badge>Later</Badge>}
            </div>
            {step.status === 'processing' && (
              <Progress
                value={Math.round(step.progress * 100)}
                aria-label={`Progress: ${step.label}`}
                className="h-1.5"
              />
            )}
          </li>
        ))}
      </ol>
    </Card>
  )
}

/** Projects from before the first speech model have no transcript. */
function OldProject({ project }: { project: ProjectDetail }) {
  return (
    <Card aria-label="Transcript" className="space-y-4">
      <CardTitle>Transcript</CardTitle>
      <p className="text-sm text-muted-foreground">
        ClipForge can write down every word of this video.
      </p>
      <TranscribeDialog project={project}>
        <Button>
          <TextIcon />
          Make the transcript
        </Button>
      </TranscribeDialog>
    </Card>
  )
}

function Facts({ project }: { project: ProjectDetail }) {
  const source = project.assets.find((asset) => asset.kind === 'source')
  const details = (source?.details ?? {}) as {
    video_codec?: string
    audio_codec?: string
    variable_frame_rate?: boolean
  }
  const facts: [string, string][] = [
    [project.source_type === 'youtube' ? 'Link' : 'File', project.source_name],
  ]
  if (source) {
    const rate = source.frame_rate ? Number(source.frame_rate.toFixed(2)) : null
    facts.push(
      ['Length', formatDuration(source.duration_ms ?? 0)],
      ['Picture', `${source.width} × ${source.height}`],
      ['Frame rate', `${rate} per second${details.variable_frame_rate ? ', uneven' : ''}`],
      ['Format', `${details.video_codec} picture, ${details.audio_codec} sound`],
    )
  }
  return (
    <Card aria-label="Original video" className="space-y-4">
      <CardTitle>Original video</CardTitle>
      <dl className="space-y-2 text-sm">
        {facts.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-4">
            <dt className="shrink-0 text-muted-foreground">{label}</dt>
            <dd className="min-w-0 text-right wrap-anywhere">{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  )
}

// In the order in which they are made.
const FILE_NAMES: Partial<Record<Asset['kind'], string>> = {
  source: 'Original video',
  steady: 'Copy with an even frame rate',
  audio: 'Sound for the transcript',
  preview: 'Preview for the player',
  thumbnail: 'Picture',
}

function Files({ assets }: { assets: Asset[] }) {
  const kinds = Object.keys(FILE_NAMES)
  // The data files of the transcript are left out. Its page has better exports.
  const sorted = assets
    .filter((asset) => FILE_NAMES[asset.kind])
    .toSorted((a, b) => kinds.indexOf(a.kind) - kinds.indexOf(b.kind))
  const total = sorted.reduce((sum, asset) => sum + asset.size_bytes, 0)
  return (
    <Card aria-label="Files" className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <CardTitle>Files</CardTitle>
        <span className="text-sm text-muted-foreground tabular-nums">{formatBytes(total)}</span>
      </div>
      {assets.length === 0 && (
        <p className="text-sm text-muted-foreground">The files appear here as they are made.</p>
      )}
      <ul className="space-y-1">
        {sorted.map((asset) => (
          <li key={asset.id} className="flex items-center gap-3 text-sm">
            <span className="min-w-0 flex-1">{FILE_NAMES[asset.kind]}</span>
            <span className="text-muted-foreground tabular-nums">
              {formatBytes(asset.size_bytes)}
            </span>
            <Button asChild variant="ghost" size="icon">
              <a href={mediaUrl(asset.id, { download: true })} download>
                <DownloadIcon />
                <span className="sr-only">Download: {FILE_NAMES[asset.kind]}</span>
              </a>
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
