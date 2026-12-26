import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { Job } from '@/api/jobs'

import { fakeApi, healthyReport, makeJob, renderApp } from './helpers'

const list = (...items: Job[]) => ({ body: { items, total: items.length } })

describe('navigation', () => {
  it('opens the status page from the menu', async () => {
    fakeApi({ 'GET /system': () => ({ body: healthyReport }), 'GET /jobs': () => list() })
    const router = renderApp('/nothing-here')
    const [link] = await screen.findAllByRole('link', { name: 'System status' })
    await userEvent.click(link!)
    expect(await screen.findByRole('heading', { name: 'System status' })).toBeVisible()
    expect(router.state.location.pathname).toBe('/system')
  })

  it('explains an unknown address', async () => {
    renderApp('/nothing-here')
    expect(await screen.findByText('This page does not exist')).toBeVisible()
  })
})

describe('system status', () => {
  it('shows each check with its facts', async () => {
    fakeApi({ 'GET /system': () => ({ body: healthyReport }), 'GET /jobs': () => list() })
    renderApp('/system')
    const card = await screen.findByRole('region', { name: 'Graphics card' })
    expect(within(card).getByText('Ready')).toBeVisible()
    expect(within(card).getByText('6.0 GB')).toBeVisible()
    expect(screen.getByText('Everything is running.')).toBeVisible()
  })

  it('shows what to do about a problem', async () => {
    const [gpu, queue] = healthyReport.checks
    const broken = {
      ...queue!,
      status: 'error',
      summary: 'Redis is not running.',
      fix: 'Start it.',
    }
    fakeApi({
      'GET /system': () => ({ body: { ...healthyReport, status: 'error', checks: [gpu, broken] } }),
      'GET /jobs': () => list(),
    })
    renderApp('/system')
    const card = await screen.findByRole('region', { name: 'Job queue' })
    expect(within(card).getByText('Problem')).toBeVisible()
    expect(within(card).getByText('Start it.')).toBeVisible()
    expect(screen.getByText('Something needs your attention.')).toBeVisible()
  })

  it('says when the backend is not answering', async () => {
    fakeApi({})
    renderApp('/system')
    expect(await screen.findByRole('alert')).toHaveTextContent('The backend is not answering')
  })
})

describe('self-test', () => {
  it('starts on the chosen worker, shows progress and can be cancelled', async () => {
    const user = userEvent.setup()
    let jobs: Job[] = []
    fakeApi({
      'GET /system': () => ({ body: healthyReport }),
      'GET /jobs': () => list(...jobs),
      'POST /jobs/self-test': (body) => {
        expect(body).toMatchObject({ queue: 'gpu' })
        jobs = [makeJob({ queue: 'gpu', status: 'processing', progress: 0.42, attempt: 1 })]
        return { status: 202, body: jobs[0] }
      },
      [`POST /jobs/${makeJob().id}/cancel`]: () => {
        jobs = [makeJob({ queue: 'gpu', status: 'cancelled', cancel_requested: true })]
        return { body: jobs[0] }
      },
    })
    renderApp('/system')
    expect(await screen.findByText(/No self-tests yet/)).toBeVisible()

    await user.click(screen.getByRole('radio', { name: 'GPU worker' }))
    await user.click(screen.getByRole('button', { name: 'Run self-test' }))
    expect(await screen.findByText('Running')).toBeVisible()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '42')

    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(await screen.findByText('Cancelled')).toBeVisible()
    await waitFor(() => expect(screen.queryByRole('progressbar')).not.toBeInTheDocument())
  })

  it('shows the reason when the queue is not running', async () => {
    const user = userEvent.setup()
    const message = 'The job queue is not running. Start Docker Desktop.'
    fakeApi({
      'GET /system': () => ({ body: healthyReport }),
      'GET /jobs': () => list(),
      'POST /jobs/self-test': () => ({
        status: 503,
        body: { error: { code: 'queue_unavailable', message, details: {}, request_id: 'r1' } },
      }),
    })
    renderApp('/system')
    await user.click(await screen.findByRole('button', { name: 'Run self-test' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })
})
