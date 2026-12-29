import {
  DownloadIcon,
  FilmIcon,
  FolderIcon,
  HardDriveIcon,
  PencilIcon,
  PlusIcon,
  ScissorsIcon,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { useRecentClips, type RecentClip } from '@/api/editor'
import { renderUrl } from '@/api/exports'
import {
  mediaUrl,
  useProjects,
  useProjectSummary,
  type Project,
  type ProjectSummary,
} from '@/api/projects'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { ProjectStatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { FirstProject } from '@/features/projects/ProjectsPage'
import { formatAgo, formatBytes, formatDuration, formatHours } from '@/lib/format'
import { cn } from '@/lib/utils'

export function DashboardPage() {
  const summary = useProjectSummary()
  const recent = useProjects({ limit: 5 })
  const clips = useRecentClips(4)
  const error = summary.error ?? recent.error ?? clips.error

  return (
    <div className="space-y-6">
      <PageHeader title="Dashboard" description="Turn long videos into short clips.">
        <Button asChild>
          <Link to="/new">
            <PlusIcon />
            New project
          </Link>
        </Button>
      </PageHeader>

      {error && <ErrorNotice error={error} />}
      {summary.data ? (
        <Totals summary={summary.data} />
      ) : (
        summary.isPending && (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {Array.from({ length: 4 }, (_, index) => (
              <Skeleton key={index} className="h-32 rounded-xl" />
            ))}
          </div>
        )
      )}

      {recent.data &&
        (recent.data.items.length === 0 ? (
          <FirstProject />
        ) : (
          <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <Card aria-label="Recent projects" className="space-y-4">
              <div className="flex items-center justify-between gap-4">
                <CardTitle>Recent projects</CardTitle>
                <Link
                  to="/projects"
                  className="rounded-sm text-sm text-primary-text hover:underline"
                >
                  Show all {recent.data.total}
                </Link>
              </div>
              <ul className="divide-y">
                {recent.data.items.map((project) => (
                  <ProjectRow key={project.id} project={project} />
                ))}
              </ul>
            </Card>
            <Card aria-label="Go on editing" className="space-y-4">
              <CardTitle>Go on editing</CardTitle>
              {clips.data?.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  Clips that you accept appear here. ClipForge finds them in the transcript of a
                  video.
                </p>
              )}
              <ul className="space-y-3">
                {clips.data?.map((clip) => (
                  <ClipRow key={clip.id} clip={clip} />
                ))}
              </ul>
            </Card>
          </div>
        ))}
    </div>
  )
}

function Totals({ summary }: { summary: ProjectSummary }) {
  const usedPercent = Math.min(100, (summary.used_bytes / summary.quota_bytes) * 100)
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Total
        icon={FolderIcon}
        tint="bg-primary/20 text-primary-text"
        label="Projects"
        value={String(summary.projects)}
      >
        {summary.processing > 0
          ? `${summary.processing} being worked on`
          : `${formatHours(summary.video_ms)} of video`}
      </Total>
      <Total
        icon={ScissorsIcon}
        tint="bg-success/10 text-success"
        label="Clips"
        value={String(summary.clips)}
      >
        accepted by you
      </Total>
      <Total
        icon={FilmIcon}
        tint="bg-info/10 text-info"
        label="Finished files"
        value={String(summary.exports)}
      >
        ready to download
      </Total>
      <Total
        icon={HardDriveIcon}
        tint="bg-warning/10 text-warning"
        label="Used storage"
        value={formatBytes(summary.used_bytes)}
      >
        <span className="block space-y-1.5">
          <Progress value={usedPercent} aria-label="Storage used" className="h-1.5" />
          <span className="block">of {formatBytes(summary.quota_bytes)}</span>
        </span>
      </Total>
    </div>
  )
}

function Total({
  icon: Icon,
  tint,
  label,
  value,
  children,
}: {
  icon: LucideIcon
  tint: string
  label: string
  value: string
  children: ReactNode
}) {
  return (
    <Card aria-label={label} className="flex items-start gap-4">
      <span className={cn('grid size-11 shrink-0 place-items-center rounded-lg', tint)}>
        <Icon aria-hidden className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-2xl font-semibold tabular-nums">{value}</p>
        <p className="text-sm">{label}</p>
        <div className="mt-1 text-xs text-muted-foreground tabular-nums">{children}</div>
      </div>
    </Card>
  )
}

function ProjectRow({ project }: { project: Project }) {
  const facts = [
    project.duration_ms !== null && formatDuration(project.duration_ms),
    project.clips > 0 && (project.clips === 1 ? '1 clip' : `${project.clips} clips`),
    formatAgo(project.created_at),
  ].filter(Boolean)
  const [to, action] =
    project.clips > 0
      ? [`/clips/${project.id}?view=accepted`, 'Clips']
      : project.has_transcript
        ? [`/clips/${project.id}`, 'Find clips']
        : [`/projects/${project.id}`, 'Open']
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-3 py-3 first:pt-0 last:pb-0">
      <div className="relative aspect-video w-28 shrink-0 overflow-hidden rounded-lg bg-muted">
        {project.thumbnail_id && (
          <img
            src={mediaUrl(project.thumbnail_id)}
            alt=""
            className="absolute inset-0 size-full object-cover"
          />
        )}
      </div>
      <div className="min-w-40 flex-1 space-y-1.5">
        <p className="truncate text-sm font-medium">
          <Link to={`/projects/${project.id}`} className="rounded-sm hover:text-primary-text">
            {project.title}
          </Link>
        </p>
        <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground tabular-nums">
          <ProjectStatusBadge status={project.status} />
          {facts.join(', ')}
        </p>
        {project.status === 'processing' && (
          <Progress
            value={Math.round(project.progress * 100)}
            aria-label={`Progress of ${project.title}`}
            className="h-1.5"
          />
        )}
      </div>
      <Button asChild size="sm" variant="outline">
        <Link to={to} aria-label={`${action}: ${project.title}`}>
          {action}
        </Link>
      </Button>
    </li>
  )
}

function ClipRow({ clip }: { clip: RecentClip }) {
  const editor = `/clips/${clip.project_id}/${clip.id}${clip.is_framed ? '/edit' : ''}`
  return (
    <li className="flex items-center gap-3">
      <Link
        to={editor}
        tabIndex={-1}
        aria-hidden
        className="block w-12 shrink-0 overflow-hidden rounded-md bg-muted"
      >
        <img src={clip.picture} alt="" className="aspect-9/16 w-full object-cover" />
      </Link>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="line-clamp-2 text-sm font-medium wrap-anywhere">{clip.title}</p>
        <p className="truncate text-xs text-muted-foreground tabular-nums">
          {formatDuration(clip.length_ms)}, {formatAgo(clip.changed_at)}
        </p>
      </div>
      {clip.render && (
        <Button asChild size="icon" variant="ghost">
          <a
            href={renderUrl(clip.render.id, { download: true })}
            aria-label={`Download ${clip.title}`}
          >
            <DownloadIcon />
          </a>
        </Button>
      )}
      <Button asChild size="icon" variant="outline">
        <Link to={editor} aria-label={`Edit ${clip.title}`}>
          <PencilIcon />
        </Link>
      </Button>
    </li>
  )
}
