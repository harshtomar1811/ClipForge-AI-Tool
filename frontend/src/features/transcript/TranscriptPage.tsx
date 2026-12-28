import {
  ArrowLeftIcon,
  AudioLinesIcon,
  DownloadIcon,
  LanguagesIcon,
  ScissorsIcon,
  SearchIcon,
  TextIcon,
} from 'lucide-react'
import {
  Fragment,
  useCallback,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { Link, useParams } from 'react-router'

import { useProject, type ProjectDetail } from '@/api/projects'
import {
  exportUrl,
  LANGUAGES,
  useRefreshTranscript,
  useStarSentences,
  useTranscript,
  useUpdateSegment,
  type Mark,
  type Segment,
  type Transcript,
} from '@/api/transcripts'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { VideoPlayer } from '@/components/VideoPlayer'
import { SegmentRow, UNSURE, type SegmentChange } from '@/features/transcript/SegmentRow'
import { TranscribeDialog } from '@/features/transcript/TranscribeDialog'
import { Accuracy, HowItWasMade, Moments, Speakers } from '@/features/transcript/TranscriptSidebar'
import { usePlayback } from '@/features/transcript/usePlayback'
import { formatDuration } from '@/lib/format'

const SPEECH_STAGES = ['transcribe', 'speakers', 'transcript']

export function TranscriptPage() {
  const { projectId = '' } = useParams()
  const [version, setVersion] = useState<number | null>(null)
  const project = useProject(projectId)
  const transcript = useTranscript(projectId, version, project.data?.has_transcript ?? false)
  const refresh = useRefreshTranscript(projectId)

  // When new work has finished, there is a new version to show.
  const isWorking =
    project.data?.jobs.some(
      (job) =>
        SPEECH_STAGES.includes(job.stage) &&
        (job.status === 'pending' || job.status === 'processing'),
    ) ?? false
  const wasWorking = useRef(false)
  useEffect(() => {
    if (wasWorking.current && !isWorking) {
      setVersion(null)
      void refresh()
    }
    wasWorking.current = isWorking
  }, [isWorking, refresh])

  const error = project.error ?? transcript.error
  if (error && !transcript.data) return <ErrorNotice error={error} />
  if (!project.data) return <Skeleton className="h-96 rounded-xl" />

  return (
    <div className="space-y-6">
      <Header project={project.data} transcript={transcript.data} onVersion={setVersion} />
      {error && <ErrorNotice error={error} />}
      {isWorking && <WorkInProgress project={project.data} />}
      {transcript.data && (
        <TranscriptView
          key={transcript.data.id}
          project={project.data}
          transcript={transcript.data}
        />
      )}
      {transcript.isLoading && <Skeleton className="h-96 rounded-xl" />}
      {!project.data.has_transcript && !isWorking && <NoTranscript project={project.data} />}
    </div>
  )
}

function Header({
  project,
  transcript,
  onVersion,
}: {
  project: ProjectDetail
  transcript: Transcript | undefined
  onVersion: (version: number) => void
}) {
  return (
    <div className="space-y-3">
      <Link
        to={`/projects/${project.id}`}
        className="flex w-fit items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeftIcon aria-hidden className="size-4" />
        <span className="line-clamp-1">{project.title}</span>
      </Link>
      <PageHeader title="Transcript">
        {transcript && (
          <>
            <Badge>
              <LanguagesIcon aria-hidden />
              {LANGUAGES[transcript.language]}
            </Badge>
            {transcript.versions.length > 1 && (
              <Select
                aria-label="Version"
                className="h-8 w-auto"
                value={transcript.version}
                onChange={(event) => onVersion(Number(event.target.value))}
              >
                {transcript.versions.map((version) => (
                  <option key={version} value={version}>
                    Version {version}
                  </option>
                ))}
              </Select>
            )}
            {(['txt', 'srt', 'json'] as const).map((format) => (
              <Button key={format} asChild size="sm" variant="outline">
                <a
                  href={exportUrl(project.id, format, transcript.version)}
                  aria-label={`Download as ${format.toUpperCase()}`}
                  download
                >
                  <DownloadIcon />
                  {format.toUpperCase()}
                </a>
              </Button>
            ))}
            <TranscribeDialog project={project}>
              <Button size="sm" variant="outline">
                Make again
              </Button>
            </TranscribeDialog>
            <Button asChild size="sm">
              <Link to={`/clips/${project.id}`}>
                <ScissorsIcon />
                Find clips
              </Link>
            </Button>
          </>
        )}
      </PageHeader>
    </div>
  )
}

function WorkInProgress({ project }: { project: ProjectDetail }) {
  const job =
    project.jobs.find((item) => item.status === 'processing') ??
    project.jobs.find((item) => item.status === 'pending')
  const percent = Math.round((job?.progress ?? 0) * 100)
  return (
    <output className="block space-y-2 rounded-xl border bg-card p-4 text-sm">
      <div className="flex justify-between gap-4">
        <span>{job ? `${job.label}: ${job.message}` : 'Waiting'}</span>
        <span className="text-muted-foreground tabular-nums">{percent}%</span>
      </div>
      <Progress value={percent} aria-label="Progress of the transcript" />
    </output>
  )
}

function NoTranscript({ project }: { project: ProjectDetail }) {
  const failed = project.jobs.find(
    (job) => SPEECH_STAGES.includes(job.stage) && job.status === 'failed',
  )
  return (
    <div className="space-y-4">
      {failed?.error_message && <ErrorNotice error={new Error(failed.error_message)} />}
      <EmptyState
        icon={TextIcon}
        title="No transcript yet"
        text="ClipForge writes down every word, with times and speakers."
      >
        <TranscribeDialog project={project}>
          <Button>Make the transcript</Button>
        </TranscribeDialog>
      </EmptyState>
    </div>
  )
}

type Filter = 'all' | 'unsure' | 'unchecked'

const FILTERS: { value: Filter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'unsure', label: 'Unsure' },
  { value: 'unchecked', label: 'Not checked' },
]

function matches(segment: Segment, filter: Filter, search: string) {
  if (filter === 'unchecked' && segment.is_checked) return false
  if (
    filter === 'unsure' &&
    (segment.is_checked || !segment.words.some((word) => (word.confidence ?? 1) < UNSURE))
  ) {
    return false
  }
  return segment.text.toLowerCase().includes(search)
}

function TranscriptView({
  project,
  transcript,
}: {
  project: ProjectDetail
  transcript: Transcript
}) {
  const { player, current, playFrom } = usePlayback(transcript.segments)
  const [filter, setFilter] = useState<Filter>('all')
  const [search, setSearch] = useState('')
  const wanted = useDeferredValue(search.trim().toLowerCase())
  const isFiltered = filter !== 'all' || wanted !== ''

  const { mutateAsync, error: changeError } = useUpdateSegment(transcript, project.id)
  const change = useCallback(
    (id: string, body: SegmentChange) => mutateAsync({ id, ...body }),
    [mutateAsync],
  )
  const { mutate: setStar, error: starError } = useStarSentences(transcript, project.id)
  const lastStar = useRef<string | null>(null)
  const star = useCallback(
    (segment: Segment, toHere: boolean) => {
      const isRange = toHere && lastStar.current !== null
      setStar({
        id: segment.id,
        is_starred: isRange || !segment.is_starred,
        through: isRange ? lastStar.current : null,
      })
      lastStar.current = segment.id
    },
    [setStar],
  )
  const error = changeError ?? starError
  const marks = useMemo(
    () => marksBeforeSegments(transcript.segments, transcript.marks),
    [transcript],
  )
  // Each new word updates this page, so the list is only made again when it changes.
  const shown = useMemo(
    () =>
      transcript.segments
        .map((segment, index) => ({ segment, index }))
        .filter(({ segment }) => matches(segment, filter, wanted)),
    [transcript, filter, wanted],
  )

  return (
    <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start">
      {/* On a small screen, the box disappears and the text goes between player and cards. */}
      <aside className="contents lg:sticky lg:top-6 lg:order-last lg:-m-1 lg:block lg:max-h-[calc(100dvh-3rem)] lg:space-y-6 lg:overflow-y-auto lg:p-1">
        {project.preview_id && (
          <VideoPlayer
            ref={player}
            project={project}
            previewId={project.preview_id}
            version={transcript.version}
            className="max-lg:max-h-[40dvh]"
          />
        )}
        <div className="order-3 space-y-6">
          <Speakers transcript={transcript} projectId={project.id} />
          <Accuracy transcript={transcript} />
          <Moments transcript={transcript} />
          <HowItWasMade transcript={transcript} />
        </div>
      </aside>

      <section aria-label="Text" className="order-2 min-w-0 space-y-4 lg:order-none">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-48 flex-1">
            <SearchIcon
              aria-hidden
              className="pointer-events-none absolute top-3 left-3 size-4 text-muted-foreground"
            />
            <Input
              type="search"
              aria-label="Search in the transcript"
              placeholder="Search"
              className="pl-9"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <SegmentedControl
            label="Which sentences to show"
            options={FILTERS}
            value={filter}
            onChange={setFilter}
          />
        </div>
        {error && <ErrorNotice error={error} />}
        <ul aria-label="Sentences" className="space-y-1">
          {shown.map(({ segment, index }) => (
            <Fragment key={segment.id}>
              {!isFiltered &&
                marks
                  .get(segment.id)
                  ?.map((mark) => <MarkRow key={mark.start_ms} mark={mark} onPlay={playFrom} />)}
              <SegmentRow
                segment={segment}
                speakers={transcript.speakers}
                playing={index === current.segment ? current.word : -1}
                onPlay={playFrom}
                onChange={change}
                onStar={star}
              />
            </Fragment>
          ))}
        </ul>
        {shown.length === 0 && (
          <p className="py-10 text-center text-sm text-muted-foreground">
            No sentence matches. {filter === 'unsure' && 'The model was sure about every word.'}
          </p>
        )}
      </section>
    </div>
  )
}

/** Sorts each mark to the sentence that follows it. */
export function marksBeforeSegments(segments: Segment[], marks: Mark[]) {
  const sorted = new Map<string, Mark[]>()
  let next = 0
  for (const mark of marks) {
    while (next < segments.length && segments[next]!.start_ms < mark.end_ms) next += 1
    const segment = segments[next]
    // A mark inside a sentence is not shown between sentences.
    const before = segments[next - 1]
    if (!segment || (before && before.end_ms > mark.start_ms)) continue
    sorted.set(segment.id, [...(sorted.get(segment.id) ?? []), mark])
  }
  return sorted
}

function MarkRow({ mark, onPlay }: { mark: Mark; onPlay: (milliseconds: number) => void }) {
  const seconds = ((mark.end_ms - mark.start_ms) / 1000).toFixed(1)
  if (mark.kind === 'silence') {
    return (
      <li className="flex items-center gap-3 px-3 text-xs text-muted-foreground">
        <span aria-hidden className="h-px flex-1 bg-border" />
        {seconds} s of silence
        <span aria-hidden className="h-px flex-1 bg-border" />
      </li>
    )
  }
  return (
    <li className="px-3">
      <button
        type="button"
        onClick={() => onPlay(mark.start_ms)}
        className="flex cursor-pointer items-center gap-2 rounded-sm text-xs text-warning hover:underline"
      >
        <AudioLinesIcon aria-hidden className="size-3.5" />
        {seconds} s of speech without text at {formatDuration(mark.start_ms)}. Listen
      </button>
    </li>
  )
}
