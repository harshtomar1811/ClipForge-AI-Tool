import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

/** Shown instead of an empty list: what belongs here, and how to get it. */
export function EmptyState({
  icon: Icon,
  title,
  text,
  children,
}: {
  icon: LucideIcon
  title: string
  text: string
  children?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center gap-4 rounded-xl border border-dashed border-input px-6 py-14 text-center">
      <span className="grid size-12 place-items-center rounded-full bg-primary/20 text-primary-text">
        <Icon aria-hidden className="size-6" />
      </span>
      <div className="max-w-sm space-y-1">
        <p className="font-medium">{title}</p>
        <p className="text-sm text-muted-foreground">{text}</p>
      </div>
      {children}
    </div>
  )
}
