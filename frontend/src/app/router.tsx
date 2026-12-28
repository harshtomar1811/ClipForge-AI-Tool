import { createBrowserRouter, type RouteObject } from 'react-router'

import { AppLayout } from '@/app/AppLayout'
import { NotFoundPage } from '@/app/NotFoundPage'
import { ClipsPage } from '@/features/clips/ClipsPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { ExportPage } from '@/features/export/ExportPage'
import { FramingPage } from '@/features/framing/FramingPage'
import { NewProjectPage } from '@/features/new-project/NewProjectPage'
import { ProjectPage } from '@/features/projects/ProjectPage'
import { ProjectsPage } from '@/features/projects/ProjectsPage'
import { QueuePage } from '@/features/queue/QueuePage'
import { TranscriptPage } from '@/features/transcript/TranscriptPage'
import { SystemPage } from '@/features/system/SystemPage'

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { path: '/', element: <DashboardPage /> },
      { path: '/new', element: <NewProjectPage /> },
      { path: '/projects', element: <ProjectsPage /> },
      { path: '/projects/:projectId', element: <ProjectPage /> },
      { path: '/projects/:projectId/transcript', element: <TranscriptPage /> },
      { path: '/clips/:projectId?', element: <ClipsPage /> },
      { path: '/clips/:projectId/:clipId', element: <FramingPage /> },
      { path: '/clips/:projectId/:clipId/export', element: <ExportPage /> },
      { path: '/queue', element: <QueuePage /> },
      { path: '/system', element: <SystemPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export function createRouter() {
  return createBrowserRouter(routes)
}
