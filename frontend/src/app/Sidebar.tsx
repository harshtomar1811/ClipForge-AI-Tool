import { NavLink } from 'react-router'

import { needsYou, usePosts } from '@/api/social'
import { navigation } from '@/app/navigation'
import { Logo } from '@/components/Logo'
import { UploadStatus } from '@/features/new-project/UploadStatus'
import { cn } from '@/lib/utils'

/**
 * The main menu. `compact` shows icons only. The words stay available to screen
 * readers, and as a tooltip.
 */
export function Sidebar({
  compact = false,
  onNavigate,
}: {
  compact?: boolean
  onNavigate?: () => void
}) {
  // Missed posts and uploads by hand should be noticed on every page.
  const waiting = usePosts().data?.filter(needsYou).length ?? 0
  return (
    <div className="flex h-full flex-col">
      <div className={cn('flex h-16 items-center px-5', compact && 'justify-center px-0')}>
        <Logo compact={compact} />
      </div>
      <nav aria-label="Main" className="flex-1 space-y-1 p-3">
        {navigation.map(({ label, path, icon: Icon }) => (
          <NavLink
            key={path}
            to={path}
            end={path === '/'}
            onClick={onNavigate}
            title={compact ? label : undefined}
            aria-label={
              path === '/posts' && waiting > 0
                ? `${label}, ${waiting} ${waiting === 1 ? 'waits' : 'wait'} for you`
                : undefined
            }
            className={({ isActive }) =>
              cn(
                'relative flex h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground',
                compact && 'justify-center px-0',
                isActive && 'bg-accent text-accent-foreground hover:bg-accent',
              )
            }
          >
            <Icon aria-hidden className="size-4 shrink-0" />
            <span className={compact ? 'sr-only' : 'flex-1'}>{label}</span>
            {path === '/posts' && waiting > 0 && (
              <span
                aria-hidden
                className={cn(
                  'grid h-5 min-w-5 place-items-center rounded-full bg-warning px-1.5 text-xs text-background tabular-nums',
                  compact && 'absolute top-0.5 right-0.5 h-4 min-w-4 px-1',
                )}
              >
                {waiting}
              </span>
            )}
          </NavLink>
        ))}
      </nav>
      <UploadStatus compact={compact} onNavigate={onNavigate} />
    </div>
  )
}
