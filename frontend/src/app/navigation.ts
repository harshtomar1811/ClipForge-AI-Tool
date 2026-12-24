import { ActivityIcon, type LucideIcon } from 'lucide-react'

export type NavigationItem = { label: string; path: string; icon: LucideIcon }

/**
 * The sidebar. A page is added here in the task that builds it, so the menu never
 * shows a page that does not work yet.
 */
export const navigation: NavigationItem[] = [
  { label: 'System status', path: '/system', icon: ActivityIcon },
]
