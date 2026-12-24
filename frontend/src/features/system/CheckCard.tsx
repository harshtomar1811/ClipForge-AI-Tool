import {
  ClapperboardIcon,
  CpuIcon,
  DatabaseIcon,
  HardDriveIcon,
  ListChecksIcon,
  MonitorIcon,
  type LucideIcon,
} from 'lucide-react'

import type { SystemCheck } from '@/api/system'
import { CheckStatusBadge } from '@/components/StatusBadge'
import { Card, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'

const LOOKS: Record<string, { icon: LucideIcon; tint: string }> = {
  gpu: { icon: CpuIcon, tint: 'bg-success/10 text-success' },
  ffmpeg: { icon: ClapperboardIcon, tint: 'bg-primary/20 text-primary-text' },
  queue: { icon: ListChecksIcon, tint: 'bg-progress/10 text-progress' },
  database: { icon: DatabaseIcon, tint: 'bg-warning/10 text-warning' },
  disk: { icon: HardDriveIcon, tint: 'bg-info/10 text-info' },
  computer: { icon: MonitorIcon, tint: 'bg-muted text-muted-foreground' },
}
const DEFAULT_LOOK = { icon: MonitorIcon, tint: 'bg-muted text-muted-foreground' }

export function CheckCard({ check }: { check: SystemCheck }) {
  const { icon: Icon, tint } = LOOKS[check.id] ?? DEFAULT_LOOK
  return (
    <Card aria-label={check.title} className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <span className={cn('grid size-9 shrink-0 place-items-center rounded-lg', tint)}>
          <Icon aria-hidden className="size-4.5" />
        </span>
        <CardTitle className="min-w-0 flex-1">{check.title}</CardTitle>
        <CheckStatusBadge status={check.status} />
      </div>

      <p className="text-sm">{check.summary}</p>

      {check.fix && (
        <p className="rounded-lg border border-input bg-muted p-3 text-sm">
          <span className="font-medium">What to do: </span>
          <span className="text-muted-foreground">{check.fix}</span>
        </p>
      )}

      {check.facts.length > 0 && (
        <dl className="mt-auto space-y-2 border-t pt-4 text-sm">
          {check.facts.map((fact) => (
            <div key={fact.label} className="flex justify-between gap-4">
              <dt className="shrink-0 text-muted-foreground">{fact.label}</dt>
              <dd className="min-w-0 text-right wrap-anywhere">{fact.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </Card>
  )
}
