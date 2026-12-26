import { FolderIcon, PlusIcon, SearchIcon } from 'lucide-react'
import { useDeferredValue, useState } from 'react'
import { Link } from 'react-router'

import { useProjects, type ProjectStatus } from '@/api/projects'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { ProjectGrid } from '@/features/projects/ProjectCard'

const PAGE_SIZE = 12

export function ProjectsPage() {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<ProjectStatus | ''>('')
  const [page, setPage] = useState(0)
  // While you type quickly, only the newest text is sent.
  const projects = useProjects({
    search: useDeferredValue(search.trim()),
    status,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  })
  const total = projects.data?.total ?? 0
  const pages = Math.ceil(total / PAGE_SIZE)
  const isFiltered = search.trim() !== '' || status !== ''

  return (
    <div className="space-y-6">
      <PageHeader title="Projects">
        <Button asChild>
          <Link to="/new">
            <PlusIcon />
            New project
          </Link>
        </Button>
      </PageHeader>

      <div className="flex flex-wrap gap-3">
        <div className="relative min-w-52 flex-1">
          <SearchIcon
            aria-hidden
            className="pointer-events-none absolute top-3 left-3 size-4 text-muted-foreground"
          />
          <Input
            type="search"
            aria-label="Search projects"
            placeholder="Search by title or file name"
            className="pl-9"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value)
              setPage(0)
            }}
          />
        </div>
        <Select
          aria-label="Status"
          className="w-auto"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value as ProjectStatus | '')
            setPage(0)
          }}
        >
          <option value="">All projects</option>
          <option value="processing">Preparing</option>
          <option value="ready">Ready</option>
          <option value="failed">Failed</option>
          <option value="cancelled">Cancelled</option>
        </Select>
      </div>

      {projects.error && <ErrorNotice error={projects.error} />}
      {projects.isPending && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} className="h-64 rounded-xl" />
          ))}
        </div>
      )}

      {projects.data &&
        (projects.data.items.length > 0 ? (
          <ProjectGrid projects={projects.data.items} />
        ) : isFiltered ? (
          <EmptyState
            icon={SearchIcon}
            title="Nothing found"
            text="No project matches. Try fewer letters, or another status."
          />
        ) : (
          <FirstProject />
        ))}

      {pages > 1 && (
        <nav aria-label="Pages" className="flex items-center justify-center gap-4 text-sm">
          <Button variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>
            Newer
          </Button>
          <span className="text-muted-foreground tabular-nums">
            Page {page + 1} of {pages}
          </span>
          <Button variant="outline" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
            Older
          </Button>
        </nav>
      )}
    </div>
  )
}

/** The invitation shown while there are no projects at all. */
export function FirstProject() {
  return (
    <EmptyState
      icon={FolderIcon}
      title="No projects yet"
      text="Add a long video, and ClipForge prepares it for you."
    >
      <Button asChild>
        <Link to="/new">
          <PlusIcon />
          Add your first video
        </Link>
      </Button>
    </EmptyState>
  )
}
