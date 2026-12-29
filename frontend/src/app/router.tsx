import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'

import { AppLayout } from '@/app/AppLayout'
import { NotFoundPage } from '@/app/NotFoundPage'
import { AccountsPage } from '@/features/accounts/AccountsPage'
import { ClipsPage } from '@/features/clips/ClipsPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { EditorPage } from '@/features/editor/EditorPage'
import { FramingPage } from '@/features/framing/FramingPage'
import { NewProjectPage } from '@/features/new-project/NewProjectPage'
import { PostPage } from '@/features/posts/PostPage'
import { PostsPage } from '@/features/posts/PostsPage'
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
      { path: '/clips/:projectId/:clipId/edit', element: <EditorPage /> },
      // The address of the export page from before the editor existed.
      {
        path: '/clips/:projectId/:clipId/export',
        element: <Navigate to="../edit?tab=export" relative="path" replace />,
      },
      { path: '/posts', element: <PostsPage /> },
      { path: '/posts/:postId', element: <PostPage /> },
      { path: '/accounts', element: <AccountsPage /> },
      { path: '/queue', element: <QueuePage /> },
      { path: '/system', element: <SystemPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export function createRouter() {
  return createBrowserRouter(routes)
}
