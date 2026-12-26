import {
  ClockIcon,
  FolderIcon,
  HardDriveIcon,
  LoaderCircleIcon,
  PlusIcon,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { useProjects, useProjectSummary, type ProjectSummary } from '@/api/projects'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { ProjectGrid } from '@/features/projects/ProjectCard'
import { FirstProject } from '@/features/projects/ProjectsPage'
import { formatBytes, formatHours } from '@/lib/format'
import { cn } from '@/lib/utils'

export function DashboardPage() {
  const summary = useProjectSummary()
  const recent = useProjects({ limit: 6 })
  const error = summary.error ?? recent.error

  return (
    <div className="space-y-8">
      <PageHeader title="Dashboard" description="Your videos on this computer.">
        <Button asChild>
          <Link to="/new">
            <PlusIcon />
            New project
          </Link>
        </Button>
      </PageHeader>

      {error && <ErrorNotice error={error} />}
      {summary.data && <Totals summary={summary.data} />}
      {summary.isPending && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-28 rounded-xl" />
          ))}
        </div>
      )}

      {recent.data && (
        <section aria-labelledby="recent" className="space-y-4">
          <div className="flex items-center justify-between gap-4">
            <h2 id="recent" className="text-base font-semibold">
              Recent projects
            </h2>
            {recent.data.total > recent.data.items.length && (
              <Link to="/projects" className="text-sm text-primary-text hover:underline">
                Show all {recent.data.total}
              </Link>
            )}
          </div>
          {recent.data.items.length > 0 ? (
            <ProjectGrid projects={recent.data.items} />
          ) : (
            <FirstProject />
          )}
        </section>
      )}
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
      />
      <Total
        icon={LoaderCircleIcon}
        tint="bg-progress/10 text-progress"
        label="Being prepared"
        value={String(summary.processing)}
      />
      <Total
        icon={ClockIcon}
        tint="bg-success/10 text-success"
        label="Length of all videos"
        value={formatHours(summary.video_ms)}
      />
      <Total
        icon={HardDriveIcon}
        tint="bg-info/10 text-info"
        label={`Used of ${formatBytes(summary.quota_bytes)}`}
        value={formatBytes(summary.used_bytes)}
      >
        <Progress value={usedPercent} aria-label="Storage used" className="mt-3 h-1.5" />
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
  children?: ReactNode
}) {
  return (
    <Card aria-label={label}>
      <div className="flex items-center gap-4">
        <span className={cn('grid size-11 shrink-0 place-items-center rounded-lg', tint)}>
          <Icon aria-hidden className="size-5" />
        </span>
        <div className="min-w-0">
          <p className="text-xl font-semibold tabular-nums">{value}</p>
          <p className="text-sm text-muted-foreground">{label}</p>
        </div>
      </div>
      {children}
    </Card>
  )
}
