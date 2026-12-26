import { NavLink } from 'react-router'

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
            className={({ isActive }) =>
              cn(
                'flex h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground',
                compact && 'justify-center px-0',
                isActive && 'bg-accent text-accent-foreground hover:bg-accent',
              )
            }
          >
            <Icon aria-hidden className="size-4 shrink-0" />
            <span className={compact ? 'sr-only' : undefined}>{label}</span>
          </NavLink>
        ))}
      </nav>
      <UploadStatus compact={compact} onNavigate={onNavigate} />
    </div>
  )
}
