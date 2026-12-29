import { NavLink } from 'react-router'

import { useClips } from '@/api/highlights'
import { useEditor } from '@/features/editor/editorContext'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

/** The other accepted clips of this video, to go on with the next one. */
export function ClipStrip() {
  const { edit } = useEditor()
  const clips = useClips(edit.project_id).data ?? []
  return (
    <nav aria-label="Clips of this video" className="min-h-0 overflow-y-auto border-r p-2.5">
      <ul className="space-y-2.5">
        {clips.map((clip) => (
          <li key={clip.id}>
            <NavLink
              to={`/clips/${edit.project_id}/${clip.id}/edit`}
              title={clip.title}
              className={({ isActive }) =>
                cn(
                  'relative block overflow-hidden rounded-lg border-2 border-transparent bg-muted opacity-70 transition-opacity hover:opacity-100',
                  isActive && 'border-primary-hover opacity-100',
                )
              }
            >
              <img
                src={clip.picture}
                alt={clip.title}
                className="aspect-9/16 w-full object-cover"
              />
              <span className="absolute right-1 bottom-1 rounded-sm bg-background/80 px-1 text-[0.65rem] tabular-nums">
                {formatDuration(clip.end_ms - clip.start_ms)}
              </span>
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
