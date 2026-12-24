import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'

import { AppLayout } from '@/app/AppLayout'
import { NotFoundPage } from '@/app/NotFoundPage'
import { SystemPage } from '@/features/system/SystemPage'

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      // The dashboard takes this place in Task 2.
      { path: '/', element: <Navigate to="/system" replace /> },
      { path: '/system', element: <SystemPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export function createRouter() {
  return createBrowserRouter(routes)
}
