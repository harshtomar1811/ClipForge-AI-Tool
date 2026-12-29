import {
  ActivityIcon,
  CalendarClockIcon,
  CirclePlusIcon,
  FolderIcon,
  LayoutDashboardIcon,
  ListVideoIcon,
  PlugIcon,
  ScissorsIcon,
  type LucideIcon,
} from 'lucide-react'

export type NavigationItem = { label: string; path: string; icon: LucideIcon }

/**
 * The sidebar. A page is added here in the task that builds it, so the menu never
 * shows a page that does not work yet.
 */
export const navigation: NavigationItem[] = [
  { label: 'Dashboard', path: '/', icon: LayoutDashboardIcon },
  { label: 'New project', path: '/new', icon: CirclePlusIcon },
  { label: 'Projects', path: '/projects', icon: FolderIcon },
  { label: 'Generated clips', path: '/clips', icon: ScissorsIcon },
  { label: 'Scheduled posts', path: '/posts', icon: CalendarClockIcon },
  { label: 'Processing queue', path: '/queue', icon: ListVideoIcon },
  { label: 'Connected accounts', path: '/accounts', icon: PlugIcon },
  { label: 'System status', path: '/system', icon: ActivityIcon },
]
