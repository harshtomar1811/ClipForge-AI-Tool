import { FilmIcon } from 'lucide-react'
import { Link } from 'react-router'

import { mediaUrl, type Project } from '@/api/projects'
import { ProjectStatusBadge } from '@/components/StatusBadge'
import { Progress } from '@/components/ui/progress'
import { formatBytes, formatDate, formatDuration } from '@/lib/format'

export function ProjectCard({ project }: { project: Project }) {
  const percent = Math.round(project.progress * 100)
  return (
    <article className="group relative flex flex-col overflow-hidden rounded-xl border bg-card transition-colors hover:border-ring">
      <div className="relative aspect-video bg-muted">
        {project.thumbnail_id ? (
          <img
            src={mediaUrl(project.thumbnail_id)}
            alt=""
            loading="lazy"
            className="absolute inset-0 size-full object-cover"
          />
        ) : (
          <span className="grid size-full place-items-center text-muted-foreground">
            <FilmIcon aria-hidden className="size-8" />
          </span>
        )}
        {project.duration_ms !== null && (
          <span className="absolute right-2 bottom-2 rounded-sm bg-background/80 px-1.5 py-0.5 text-xs font-medium tabular-nums">
            {formatDuration(project.duration_ms)}
          </span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-3 p-4">
        <h3 className="line-clamp-2 text-sm font-medium wrap-anywhere">
          {/* The link covers the whole card, so all of it can be clicked. */}
          <Link to={`/projects/${project.id}`} className="after:absolute after:inset-0">
            {project.title}
          </Link>
        </h3>
        <div className="mt-auto flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>
            {project.status === 'processing' || project.size_bytes === 0
              ? formatDate(project.created_at)
              : formatBytes(project.size_bytes)}
          </span>
          <ProjectStatusBadge status={project.status} />
        </div>
        {project.status === 'processing' && (
          <Progress value={percent} aria-label={`Progress of ${project.title}`} className="h-1.5" />
        )}
      </div>
    </article>
  )
}

export function ProjectGrid({ projects }: { projects: Project[] }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {projects.map((project) => (
        <li key={project.id} className="grid">
          <ProjectCard project={project} />
        </li>
      ))}
    </ul>
  )
}
