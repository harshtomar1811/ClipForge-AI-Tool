import { CircleXIcon, DownloadIcon, PlayIcon, SendIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { isRunning, renderUrl, useDeleteRender, type Render } from '@/api/exports'
import { useCancelJob } from '@/api/jobs'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { formatBytes, formatDate, formatDuration } from '@/lib/format'

/** Every file that was made from this clip, and the ones that are on their way. */
export function FinishedExports({ renders }: { renders: Render[] }) {
  const [playing, setPlaying] = useState<string | null>(null)
  const remove = useDeleteRender()
  if (renders.length === 0) return null
  return (
    <Card aria-label="Your exports" className="space-y-4">
      <CardTitle>Your exports</CardTitle>
      {remove.error && <ErrorNotice error={remove.error} />}
      <ul className="space-y-3">
        {renders.map((render) => (
          <li key={render.id} className="space-y-3 rounded-lg border border-input p-4 text-sm">
            {isRunning(render) ? (
              <Running render={render} />
            ) : (
              <div className="flex flex-wrap items-center gap-3">
                <div className="min-w-48 flex-1 space-y-1">
                  <p className="font-medium">
                    {render.height === 3840 ? '4K' : 'Full HD'}
                    {render.status === 'completed' &&
                      `, ${formatDuration(render.duration_ms ?? 0)}, ${formatBytes(render.size_bytes ?? 0)}`}
                  </p>
                  <Details render={render} />
                </div>
                {render.status === 'completed' && (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      aria-pressed={playing === render.id}
                      onClick={() => setPlaying(playing === render.id ? null : render.id)}
                    >
                      <PlayIcon />
                      {playing === render.id ? 'Close' : 'Play'}
                    </Button>
                    <Button asChild size="sm">
                      <a href={renderUrl(render.id, { download: true })}>
                        <DownloadIcon />
                        Download
                      </a>
                    </Button>
                    <Button asChild size="sm" variant="outline">
                      <Link to={`/posts/new?render=${render.id}`}>
                        <SendIcon />
                        Post
                      </Link>
                    </Button>
                  </>
                )}
                <ConfirmDialog
                  title="Delete this export?"
                  text="The file is deleted. The clip and your choices stay, so you can export it again."
                  action="Delete export"
                  onConfirm={() => remove.mutate(render.id)}
                >
                  <Button size="sm" variant="ghost" aria-label="Delete this export">
                    <Trash2Icon />
                  </Button>
                </ConfirmDialog>
              </div>
            )}
            {playing === render.id && (
              // The captions are part of the picture.
              <video
                controls
                autoPlay
                playsInline
                src={renderUrl(render.id)}
                aria-label={`The finished clip ${render.title}`}
                className="mx-auto aspect-9/16 max-h-[70dvh] rounded-lg bg-screen"
              >
                <track kind="captions" />
              </video>
            )}
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Running({ render }: { render: Render }) {
  const cancel = useCancelJob()
  const percent = Math.round(render.progress * 100)
  return (
    <div className="flex items-center gap-4">
      <output className="block flex-1 space-y-2">
        <span className="flex justify-between gap-4">
          <span>
            {render.height === 3840 ? '4K' : 'Full HD'}: {render.message || 'Waiting'}
          </span>
          <span className="text-muted-foreground tabular-nums">{percent}%</span>
        </span>
        <Progress value={percent} aria-label="Progress of the export" />
      </output>
      <Button
        size="sm"
        variant="outline"
        disabled={cancel.isPending || !render.job_id}
        onClick={() => render.job_id && cancel.mutate(render.job_id)}
      >
        Cancel
      </Button>
    </div>
  )
}

function Details({ render }: { render: Render }) {
  const { report } = render
  if (render.status !== 'completed') {
    return (
      <p className="flex items-start gap-2 text-muted-foreground">
        <CircleXIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
        {render.status === 'cancelled' ? 'Cancelled' : (render.error_message ?? render.message)}
      </p>
    )
  }
  return (
    <div className="space-y-1 text-muted-foreground">
      <p>
        Version {render.version}, {formatDate(render.finished_at ?? render.created_at)}
        {report &&
          `. Took ${formatDuration(report.seconds * 1000)} on the ${report.encoder === 'libx264' ? 'processor' : 'graphics card'}`}
        .
      </p>
      {report?.notes?.map((note) => (
        <p key={note} className="text-warning">
          {note}
        </p>
      ))}
    </div>
  )
}
