import { InfoIcon, ScissorsIcon, SlidersHorizontalIcon, SparklesIcon, TextIcon } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router'

import { ApiError } from '@/api/client'
import {
  HIGHLIGHTS_STAGE,
  useClips,
  useDecide,
  useHighlightOptions,
  useHighlights,
  useRefreshHighlights,
  type Decision,
  type HighlightRun,
  type Highlights,
} from '@/api/highlights'
import { isActive } from '@/api/jobs'
import { useProject, useProjects, type ProjectDetail } from '@/api/projects'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { JobProgress } from '@/components/JobProgress'
import { PageHeader } from '@/components/PageHeader'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Select } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { VideoPlayer } from '@/components/VideoPlayer'
import { AcceptedClips } from '@/features/clips/AcceptedClips'
import { CandidateCard } from '@/features/clips/CandidateCard'
import { applyFilters, LENGTHS, readFilters, SCORES, SORTINGS } from '@/features/clips/filters'
import { FindClipsDialog, ModelProblem } from '@/features/clips/FindClipsDialog'
import { useClipPlayer } from '@/features/clips/useClipPlayer'
import { WeightsDialog } from '@/features/clips/WeightsDialog'
import { formatDate, formatDuration } from '@/lib/format'

/** Without a project in the address, the newest one with a transcript opens. */
export function ClipsPage() {
  const { projectId } = useParams()
  const projects = useProjects({ limit: 100 })
  const usable = projects.data?.items.filter((project) => project.has_transcript) ?? []

  if (projectId) {
    return <ProjectClips key={projectId} projectId={projectId} choices={usable} />
  }
  if (projects.error) return <ErrorNotice error={projects.error} />
  if (!projects.data) return <Skeleton className="h-96 rounded-xl" />
  if (usable[0]) return <Navigate to={`/clips/${usable[0].id}`} replace />
  return (
    <div className="space-y-6">
      <PageHeader title="Generated clips" />
      <EmptyState
        icon={ScissorsIcon}
        title="No transcript yet"
        text="ClipForge finds clips in the transcript of a video. Add a video first."
      >
        <Button asChild>
          <Link to="/new">Add a video</Link>
        </Button>
      </EmptyState>
    </div>
  )
}

function ProjectClips({
  projectId,
  choices,
}: {
  projectId: string
  choices: { id: string; title: string }[]
}) {
  const navigate = useNavigate()
  const [runId, setRunId] = useState<string | null>(null)
  const project = useProject(projectId)
  const highlights = useHighlights(projectId, runId, project.data?.has_transcript ?? false)
  const refresh = useRefreshHighlights(projectId)

  // The newest job of this kind. There is never more than one.
  const job = project.data?.jobs.find((item) => item.stage === HIGHLIGHTS_STAGE)
  const isWorking = job !== undefined && isActive(job)
  const wasWorking = useRef(false)
  useEffect(() => {
    if (wasWorking.current && !isWorking) {
      setRunId(null)
      void refresh()
    }
    wasWorking.current = isWorking
  }, [isWorking, refresh])

  const isEmpty = highlights.error instanceof ApiError && highlights.error.status === 404
  const error = project.error ?? (isEmpty ? null : highlights.error)
  if (error && !highlights.data) return <ErrorNotice error={error} />
  if (!project.data) return <Skeleton className="h-96 rounded-xl" />

  const run = highlights.data?.run
  return (
    <div className="space-y-6">
      <PageHeader title="Generated clips">
        <Select
          aria-label="Project"
          className="h-8 w-auto max-w-64"
          value={projectId}
          onChange={(event) => void navigate(`/clips/${event.target.value}`)}
        >
          {!choices.some((choice) => choice.id === projectId) && (
            <option value={projectId}>{project.data.title}</option>
          )}
          {choices.map((choice) => (
            <option key={choice.id} value={choice.id}>
              {choice.title}
            </option>
          ))}
        </Select>
        <Button asChild size="sm" variant="outline">
          <Link to={`/projects/${projectId}/transcript`}>
            <TextIcon />
            Transcript
          </Link>
        </Button>
        {run && (
          <>
            <WeightsDialog key={run.id} projectId={projectId} run={run}>
              <Button size="sm" variant="outline">
                <SlidersHorizontalIcon />
                What matters most
              </Button>
            </WeightsDialog>
            {!isWorking && (
              <FindClipsDialog key={`find-${run.id}`} projectId={projectId} last={run}>
                <Button size="sm">
                  <SparklesIcon />
                  Search again
                </Button>
              </FindClipsDialog>
            )}
          </>
        )}
      </PageHeader>
      {isWorking && <JobProgress job={job} label="Progress of the search" />}
      {job?.status === 'failed' && job.error_message && (
        <ErrorNotice error={new Error(job.error_message)} />
      )}
      {highlights.data && (
        <Suggestions
          key={highlights.data.run.id}
          project={project.data}
          highlights={highlights.data}
          onRun={setRunId}
        />
      )}
      {highlights.isLoading && <Skeleton className="h-96 rounded-xl" />}
      {!highlights.data && !highlights.isLoading && !isWorking && (
        <NothingYet project={project.data} />
      )}
    </div>
  )
}

function NothingYet({ project }: { project: ProjectDetail }) {
  if (!project.has_transcript) {
    return (
      <EmptyState
        icon={TextIcon}
        title="No transcript yet"
        text="Clips are found in the transcript. Make it first."
      >
        <Button asChild>
          <Link to={`/projects/${project.id}/transcript`}>Go to the transcript</Link>
        </Button>
      </EmptyState>
    )
  }
  return (
    <EmptyState
      icon={SparklesIcon}
      title="No suggestions yet"
      text="ClipForge can read the transcript and suggest the best moments for short clips."
    >
      <FindClipsDialog projectId={project.id}>
        <Button>Find clips</Button>
      </FindClipsDialog>
    </EmptyState>
  )
}

const VIEWS = ['suggested', 'accepted', 'rejected'] as const

function Suggestions({
  project,
  highlights,
  onRun,
}: {
  project: ProjectDetail
  highlights: Highlights
  onRun: (runId: string) => void
}) {
  // In the address, so that the way back from a clip leads to the right list.
  const [query, setQuery] = useSearchParams()
  const view = VIEWS.find((name) => name === query.get('view')) ?? 'suggested'
  const { run, candidates } = highlights
  const criteria = useHighlightOptions().data?.criteria ?? []
  const clips = useClips(project.id)
  const { mutate, isPending, error } = useDecide(project.id)
  const decide = useCallback((decision: Decision) => mutate(decision), [mutate])
  const { player, playing, play, stop } = useClipPlayer()

  const suggested = candidates.filter((clip) => clip.status === 'suggested' && clip.rank !== null)
  const rejected = candidates.filter((clip) => clip.status === 'rejected')
  const filters = readFilters(query)
  const all = view === 'rejected' ? rejected : suggested
  const shown = applyFilters(all, filters)
  /** Everything about the view is in the address, so a reload keeps it. */
  const setAddress = (name: string, value: string, usual: string) =>
    setQuery(
      (old) => {
        const next = new URLSearchParams(old)
        if (value === usual) next.delete(name)
        else next.set(name, value)
        return next
      },
      { replace: true },
    )

  return (
    <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start">
      {/* On a small screen, the box disappears and the list goes between player and card. */}
      <aside className="contents lg:sticky lg:top-6 lg:order-last lg:-m-1 lg:block lg:max-h-[calc(100dvh-3rem)] lg:space-y-6 lg:overflow-y-auto lg:p-1">
        {project.preview_id && (
          <VideoPlayer
            ref={player}
            project={project}
            previewId={project.preview_id}
            version={run.transcript_version}
            className="max-lg:max-h-[40dvh]"
          />
        )}
        <div className="order-3">
          <HowTheyWereFound highlights={highlights} onRun={onRun} />
        </div>
      </aside>

      <section aria-label="Clips" className="order-2 min-w-0 space-y-4 lg:order-none">
        <p className="flex items-start gap-2 text-sm text-muted-foreground">
          <InfoIcon aria-hidden className="mt-0.5 size-4 shrink-0" />
          The score says how well a clip answers eight questions. It does not predict views.
        </p>
        <Warnings run={run} project={project} />
        <div className="flex flex-wrap items-center gap-3">
          <SegmentedControl
            label="Which clips to show"
            options={[
              { value: 'suggested', label: `Suggested ${suggested.length}` },
              { value: 'accepted', label: `Accepted ${clips.data?.length ?? 0}` },
              { value: 'rejected', label: `Rejected ${rejected.length}` },
            ]}
            value={view}
            onChange={(next) => setAddress('view', next, 'suggested')}
          />
          {view !== 'accepted' && (
            <>
              <Choice
                label="Order"
                options={SORTINGS}
                value={filters.sorting}
                onChange={(value) => setAddress('sort', value, 'best')}
              />
              <Choice
                label="Length"
                options={LENGTHS}
                value={filters.length}
                onChange={(value) => setAddress('length', value, 'all')}
              />
              <Choice
                label="Score"
                options={SCORES}
                value={String(filters.score)}
                onChange={(value) => setAddress('score', value, 'all')}
              />
            </>
          )}
        </div>
        {error && <ErrorNotice error={error} />}
        {view === 'accepted' ? (
          <AcceptedClips
            project={project}
            clips={clips.data ?? []}
            playing={playing}
            isBusy={isPending}
            onPlay={play}
            onDecide={decide}
          />
        ) : (
          <ul className="space-y-4">
            {shown.map((clip) => (
              <li key={clip.id}>
                <CandidateCard
                  projectId={project.id}
                  clip={clip}
                  criteria={criteria}
                  isPlaying={playing === clip.id}
                  isBusy={isPending}
                  onPlay={play}
                  onStop={stop}
                  onDecide={decide}
                />
              </li>
            ))}
            {shown.length === 0 && (
              <li className="py-10 text-center text-sm text-muted-foreground">
                {all.length > 0
                  ? 'No clip fits these filters.'
                  : view === 'rejected'
                    ? 'You rejected no clip.'
                    : 'You decided about every suggestion. Search again for other lengths or topics.'}
              </li>
            )}
          </ul>
        )}
      </section>
    </div>
  )
}

function Choice({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: Record<string, string>
  value: string
  onChange: (value: string) => void
}) {
  return (
    <Select
      aria-label={label}
      className="h-9 w-auto"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      {Object.entries(options).map(([id, name]) => (
        <option key={id} value={id}>
          {name}
        </option>
      ))}
    </Select>
  )
}

function Warnings({ run, project }: { run: HighlightRun; project: ProjectDetail }) {
  const options = useHighlightOptions()
  return (
    <>
      {run.measured_only && (
        <div className="space-y-2 rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm">
          <p className="font-medium">Only measured signals were used</p>
          <p className="text-muted-foreground">
            The language model did not read these clips. The ranking looks at questions, numbers,
            pauses and loudness, and is less exact.
          </p>
          {options.data?.problem ? (
            <ModelProblem options={options.data} />
          ) : (
            options.data && <p>The model is ready now. Search again to use it.</p>
          )}
        </div>
      )}
      {run.is_outdated && (
        <output className="block rounded-lg border bg-card p-4 text-sm text-muted-foreground">
          There is a newer transcript of {project.title}. Search again to use it.
        </output>
      )}
    </>
  )
}

function HowTheyWereFound({
  highlights: { run, runs },
  onRun,
}: {
  highlights: Highlights
  onRun: (runId: string) => void
}) {
  const { report } = run
  return (
    <Card aria-label="How they were found" className="space-y-4 text-sm">
      <CardTitle>How they were found</CardTitle>
      {runs.length > 1 && (
        <Select aria-label="Search" value={run.id} onChange={(event) => onRun(event.target.value)}>
          {runs.map((item) => (
            <option key={item.id} value={item.id}>
              {formatDate(item.created_at)}
            </option>
          ))}
        </Select>
      )}
      <p className="text-muted-foreground">
        {run.possible.toLocaleString()} possible clips of {run.min_ms / 1000} to {run.max_ms / 1000}{' '}
        seconds. The best {run.compared} were compared
        {run.topic && ` for the topic "${run.topic}"`}.
      </p>
      <div className="space-y-1">
        <p>{report.model}</p>
        <p className="text-muted-foreground">
          {report.device}, took {formatDuration(report.seconds * 1000)}
          {report.gpu_memory_mb != null &&
            `, ${(report.gpu_memory_mb / 1024).toFixed(1)} GB of graphics memory`}
        </p>
        {report.notes?.map((note) => (
          <p key={note} className="text-warning">
            {note}
          </p>
        ))}
      </div>
      {run.summary && (
        <div className="space-y-1">
          <p className="font-medium">What the model understood</p>
          <p className="text-muted-foreground">{run.summary}</p>
        </div>
      )}
    </Card>
  )
}
