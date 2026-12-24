import { QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'

import type { Job } from '@/api/jobs'
import type { SystemReport } from '@/api/system'
import { createQueryClient } from '@/app/queryClient'
import { routes } from '@/app/router'

/** Shows the real application at an address. Only the network is replaced. */
export function renderApp(path: string) {
  const client = createQueryClient()
  client.setDefaultOptions({ queries: { networkMode: 'always', retry: false } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

type Answer = { status?: number; body: unknown }

/** Answers requests from a list such as `{ 'GET /system': () => ({ body: report }) }`. */
export function fakeApi(handlers: Record<string, (body: unknown) => Answer>) {
  const calls: string[] = []
  vi.stubGlobal('fetch', async (address: string, options: RequestInit = {}) => {
    const path = address.replace('/api/v1', '').split('?')[0]
    const name = `${options.method ?? 'GET'} ${path}`
    calls.push(name)
    const handler = handlers[name]
    if (!handler) throw new TypeError(`No answer prepared for ${name}`)
    const { status = 200, body } = handler(options.body ? JSON.parse(String(options.body)) : null)
    return new Response(JSON.stringify(body), { status })
  })
  return calls
}

export function makeJob(changes: Partial<Job> = {}): Job {
  return {
    id: '11111111-1111-4111-8111-111111111111',
    stage: 'self_test',
    queue: 'cpu',
    status: 'pending',
    progress: 0,
    message: 'Waiting for a worker',
    attempt: 0,
    max_attempts: 3,
    cancel_requested: false,
    result: null,
    error_code: null,
    error_message: null,
    created_at: '2026-12-23T12:00:00Z',
    started_at: null,
    finished_at: null,
    ...changes,
  }
}

export const healthyReport: SystemReport = {
  status: 'ok',
  version: '0.1.0',
  checked_at: '2026-12-23T12:00:00Z',
  checks: [
    {
      id: 'gpu',
      title: 'Graphics card',
      status: 'ok',
      summary: 'NVIDIA GeForce RTX 4050 Laptop GPU',
      fix: '',
      facts: [{ label: 'GPU memory', value: '6.0 GB' }],
    },
    {
      id: 'queue',
      title: 'Job queue',
      status: 'ok',
      summary: 'Redis and both workers are ready',
      fix: '',
      facts: [],
    },
  ],
}
