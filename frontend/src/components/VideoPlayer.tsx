import type { Ref } from 'react'

import { mediaUrl, type Project } from '@/api/projects'
import { exportUrl } from '@/api/transcripts'
import { cn } from '@/lib/utils'

/** Plays the preview of a project. Captions can be switched on in the player. */
export function VideoPlayer({
  project,
  previewId,
  version,
  className,
  ref,
}: {
  project: Project
  previewId: string
  version?: number
  className?: string
  ref?: Ref<HTMLVideoElement>
}) {
  return (
    <video
      ref={ref}
      key={previewId}
      aria-label={`Preview of ${project.title}`}
      controls
      playsInline
      preload="metadata"
      poster={project.thumbnail_id ? mediaUrl(project.thumbnail_id) : undefined}
      src={mediaUrl(previewId)}
      className={cn('aspect-video w-full rounded-xl border bg-screen', className)}
    >
      <track
        kind="captions"
        label="Transcript"
        src={project.has_transcript ? exportUrl(project.id, 'vtt', version) : undefined}
      />
    </video>
  )
}
