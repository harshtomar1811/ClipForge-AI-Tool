import {
  BanIcon,
  CircleCheckIcon,
  CircleXIcon,
  ClockIcon,
  LoaderCircleIcon,
  TriangleAlertIcon,
  type LucideIcon,
} from 'lucide-react'

import type { Job } from '@/api/jobs'
import type { ProjectStatus } from '@/api/projects'
import type { CheckStatus } from '@/api/system'
import { Badge, type BadgeVariant } from '@/components/ui/badge'

type Look = { label: string; variant: BadgeVariant; icon: LucideIcon; spin?: boolean }

// Colour is never the only sign. Every status also has an icon and a word.
const CHECK_LOOKS: Record<CheckStatus, Look> = {
  ok: { label: 'Ready', variant: 'success', icon: CircleCheckIcon },
  warning: { label: 'Limited', variant: 'warning', icon: TriangleAlertIcon },
  error: { label: 'Problem', variant: 'error', icon: CircleXIcon },
}

const JOB_LOOKS: Record<Job['status'], Look> = {
  pending: { label: 'Waiting', variant: 'neutral', icon: ClockIcon },
  processing: { label: 'Running', variant: 'info', icon: LoaderCircleIcon, spin: true },
  completed: { label: 'Completed', variant: 'success', icon: CircleCheckIcon },
  failed: { label: 'Failed', variant: 'error', icon: CircleXIcon },
  cancelled: { label: 'Cancelled', variant: 'neutral', icon: BanIcon },
}

const PROJECT_LOOKS: Record<ProjectStatus, Look> = {
  processing: { label: 'Preparing', variant: 'info', icon: LoaderCircleIcon, spin: true },
  ready: { label: 'Ready', variant: 'success', icon: CircleCheckIcon },
  failed: { label: 'Failed', variant: 'error', icon: CircleXIcon },
  cancelled: { label: 'Cancelled', variant: 'neutral', icon: BanIcon },
}

function StatusBadge({ look: { label, variant, icon: Icon, spin } }: { look: Look }) {
  return (
    <Badge variant={variant}>
      <Icon aria-hidden className={spin ? 'animate-spin motion-reduce:animate-none' : undefined} />
      {label}
    </Badge>
  )
}

export function CheckStatusBadge({ status }: { status: CheckStatus }) {
  return <StatusBadge look={CHECK_LOOKS[status]} />
}

export function JobStatusBadge({ status }: { status: Job['status'] }) {
  return <StatusBadge look={JOB_LOOKS[status]} />
}

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  return <StatusBadge look={PROJECT_LOOKS[status]} />
}
