import { cn } from '@/lib/utils'

/** The ClipForge mark: a play button with a cut through it. */
export function Logo({ compact = false, className }: { compact?: boolean; className?: string }) {
  return (
    <span className={cn('flex items-center gap-3', className)}>
      <img src="/favicon.svg" alt="" className="size-8" />
      <span className={cn('text-base font-semibold tracking-tight', compact && 'sr-only')}>
        ClipForge AI
      </span>
    </span>
  )
}
