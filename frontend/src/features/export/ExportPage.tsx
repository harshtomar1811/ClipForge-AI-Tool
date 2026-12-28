import { ArrowLeftIcon, CropIcon, FrameIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { useClipEdit, usePlan, useSaveChoices, type Choices, type ClipEdit } from '@/api/exports'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { CaptionOptions, HeadlineOptions, MoreOptions } from '@/features/export/LookOptions'
import { ExactPicture } from '@/features/export/ExactPicture'
import { ExportOptions } from '@/features/export/ExportOptions'
import { FinishedExports } from '@/features/export/FinishedExports'
import { SpeechOptions } from '@/features/export/SpeechOptions'
import { useSettled } from '@/lib/useSettled'

/** The last step for one clip: captions, headline, cuts, and the finished file. */
export function ExportPage() {
  const { projectId = '', clipId = '' } = useParams()
  const edit = useClipEdit(clipId)
  if (edit.error && !edit.data) return <ErrorNotice error={edit.error} />
  if (!edit.data) return <Skeleton className="h-96 rounded-xl" />
  const frame = `/clips/${projectId}/${clipId}`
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
        <PageHeader title={edit.data.title}>
          <Button asChild size="sm" variant="outline">
            <Link to={frame}>
              <CropIcon />
              Vertical frame
            </Link>
          </Button>
        </PageHeader>
      </div>
      {edit.data.is_framed ? (
        <Editor key={clipId} edit={edit.data} />
      ) : (
        <EmptyState
          icon={FrameIcon}
          title="No vertical frame yet"
          text="Before a clip can be exported, ClipForge must know what to show on a vertical screen."
        >
          <Button asChild>
            <Link to={frame}>Frame this clip</Link>
          </Button>
        </EmptyState>
      )}
    </div>
  )
}

function Editor({ edit }: { edit: ClipEdit }) {
  const [choices, setChoices] = useState(edit.choices as Choices)
  const change = (changes: Partial<Choices>) => setChoices((old) => ({ ...old, ...changes }))
  // Typing a headline should not draw a picture for every letter.
  const settled = useSettled(choices, 400)
  const trial = usePlan(edit.id, settled, true)
  const plan = trial.data ?? edit.plan!
  const save = useSaveChoices(edit.id)
  const isSaved = JSON.stringify(choices) === JSON.stringify(edit.choices)

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[17rem_minmax(0,1fr)] xl:grid-cols-[20rem_minmax(0,1fr)]">
      <ExactPicture clipId={edit.id} choices={settled} lengthMs={plan.length_ms} />
      <div className="min-w-0 space-y-6">
        <FinishedExports renders={edit.renders} />
        {trial.error && <ErrorNotice error={trial.error} />}
        <CaptionOptions projectId={edit.project_id} choices={choices} onChange={change} />
        <HeadlineOptions choices={choices} onChange={change} />
        <SpeechOptions edit={edit} plan={plan} choices={choices} onChange={change} />
        <MoreOptions choices={choices} zooms={plan.zooms} onChange={change} />
        <ExportOptions
          edit={edit}
          plan={plan}
          choices={choices}
          isSaved={isSaved && edit.versions.length > 0}
          isSaving={save.isPending}
          onSave={() => save.mutate(choices)}
        />
        {save.error && <ErrorNotice error={save.error} />}
      </div>
    </div>
  )
}
