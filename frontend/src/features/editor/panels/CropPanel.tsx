import { CropIcon } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link } from 'react-router'

import { FRAMING_STAGE, useChangePart, useFrameClip } from '@/api/framing'
import { isActive } from '@/api/jobs'
import { useProject } from '@/api/projects'
import { ErrorNotice } from '@/components/ErrorNotice'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useClock } from '@/features/editor/clock'
import { useEditor } from '@/features/editor/editorContext'
import { PartEditor } from '@/features/framing/PartEditor'
import { partAt } from '@/features/framing/geometry'

/** Who is in the picture at this moment. */
export function CropPanel({ onReframed }: { onReframed: () => void }) {
  const { edit, crop, clock, preview, cropChanged, tryPart } = useEditor()
  const change = useChangePart(edit.id)
  const time = useClock(clock, Math.round)

  // The new layout has arrived, so the one that was tried out is no longer needed.
  useEffect(() => tryPart(null), [crop, tryPart])

  if (!crop) return <Skeleton className="h-64 rounded-xl" />
  const isFramed = time >= crop.start_ms && time < crop.end_ms
  const part = isFramed ? partAt(crop.parts, time) : undefined
  return (
    <div className="space-y-5">
      <MissingFrame onReframed={onReframed} />
      {part ? (
        <PartEditor
          crop={crop}
          part={part}
          number={crop.parts.indexOf(part) + 1}
          time={time}
          isBusy={change.isPending}
          onChange={(action) => {
            preview.pause()
            change.mutate(action, { onSuccess: (after) => cropChanged(crop, after) })
          }}
          onTry={tryPart}
        />
      ) : (
        <p className="text-sm text-muted-foreground">
          The whole picture is shown at this moment, because nobody looked for faces here yet.
        </p>
      )}
      {change.error && <ErrorNotice error={change.error} />}
      <div className="flex flex-wrap gap-2">
        {crop.parts.length > 1 && (
          <>
            <Step direction={-1} />
            <Step direction={1} />
          </>
        )}
        <Button asChild size="sm" variant="ghost">
          <Link to={`/clips/${edit.project_id}/${edit.id}`}>
            <CropIcon />
            See the original with all faces
          </Link>
        </Button>
      </div>
    </div>
  )
}

function Step({ direction }: { direction: -1 | 1 }) {
  const { crop, clock, preview } = useEditor()
  const move = () => {
    const parts = crop?.parts ?? []
    const now = partAt(parts, clock.get())
    const next = now && parts[parts.indexOf(now) + direction]
    if (next) preview.seek(next.start_ms + 20)
  }
  return (
    <Button size="sm" variant="outline" onClick={move}>
      {direction === 1 ? 'Next part' : 'Previous part'}
    </Button>
  )
}

/** You made the clip longer than what was framed. */
export function MissingFrame({ onReframed }: { onReframed: () => void }) {
  const { edit, choices, saveNow } = useEditor()
  const frame = useFrameClip()
  const project = useProject(edit.project_id)
  const job = project.data?.jobs.find(
    (item) => item.clip_id === edit.id && item.stage === FRAMING_STAGE,
  )
  const isWorking = job !== undefined && isActive(job)
  const wasWorking = useRef(false)
  useEffect(() => {
    if (wasWorking.current && !isWorking) onReframed()
    wasWorking.current = isWorking
  }, [isWorking, onReframed])

  if (isWorking) return <JobProgress job={job} label="Progress of the vertical frame" />
  const isMissing =
    choices.start_ms < (edit.framed_start_ms ?? 0) || choices.end_ms > (edit.framed_end_ms ?? 0)
  if (!isMissing) return null
  return (
    <div className="space-y-3 rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm">
      <p>
        You made this clip longer. The new pieces show the whole picture, because nobody looked for
        faces there yet.
      </p>
      <Button
        size="sm"
        disabled={frame.isPending}
        onClick={() =>
          void saveNow().then(
            () => frame.mutate(edit.id),
            () => {},
          )
        }
      >
        <CropIcon />
        Frame the new pieces
      </Button>
      {frame.error && <ErrorNotice error={frame.error} />}
    </div>
  )
}
