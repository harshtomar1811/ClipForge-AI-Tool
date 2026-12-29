import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ProjectDetail } from '@/api/projects'

import { fakeApi, makeJob, makeProject, renderApp, sourceOptions } from './helpers'

const project = makeProject()
const address = `/projects/${project.id}`
const summary = {
  projects: 1,
  processing: 0,
  video_ms: 95_000,
  clips: 12,
  exports: 7,
  used_bytes: 50 * 1024 ** 3,
  quota_bytes: 100 * 1024 ** 3,
}
const list = (...items: ProjectDetail[]) => ({ body: { items, total: items.length } })
const failure = (status: number, code: string, message: string, details = {}) => ({
  status,
  body: { error: { code, message, details, request_id: 'abc' } },
})

const recentClip = {
  id: 'clip',
  project_id: 'project',
  project_title: 'Interview',
  title: 'The oven',
  length_ms: 46_000,
  is_framed: true,
  is_edited: true,
  changed_at: '2026-12-28T12:00:00Z',
  picture: '/picture',
  render: { id: 'render', status: 'completed' },
}

describe('dashboard', () => {
  it('shows real totals and the newest projects', async () => {
    fakeApi({
      'GET /projects/summary': () => ({ body: summary }),
      'GET /projects': () => list(project),
      'GET /clips': () => ({ body: [recentClip] }),
    })
    renderApp('/')
    const storage = await screen.findByRole('region', { name: 'Used storage' })
    expect(within(storage).getByText('50 GB')).toBeVisible()
    expect(within(storage).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50')
    expect(within(storage).getByText('of 100 GB')).toBeVisible()
    expect(
      within(screen.getByRole('region', { name: 'Finished files' })).getByText('7'),
    ).toBeVisible()
    expect(await screen.findByRole('link', { name: 'Interview' })).toHaveAttribute('href', address)
    // The way on depends on how far a project is.
    expect(screen.getByRole('link', { name: 'Open: Interview' })).toHaveAttribute('href', address)
    const clips = within(screen.getByRole('region', { name: 'Go on editing' }))
    expect(await clips.findByRole('link', { name: 'Edit The oven' })).toHaveAttribute(
      'href',
      '/clips/project/clip/edit',
    )
    expect(clips.getByRole('link', { name: 'Download The oven' })).toHaveAttribute(
      'href',
      '/api/v1/renders/render/file?download=true',
    )
  })

  it('invites you to add a video when there is none', async () => {
    fakeApi({
      'GET /projects/summary': () => ({ body: { ...summary, projects: 0 } }),
      'GET /projects': () => list(),
      'GET /clips': () => ({ body: [] }),
    })
    renderApp('/')
    expect(await screen.findByRole('link', { name: 'Add your first video' })).toBeVisible()
  })
})

/** Stands in for the browser's XMLHttpRequest, so a test decides how an upload goes. */
class FakeRequest extends EventTarget {
  static last: FakeRequest
  upload = new EventTarget()
  status = 0
  response: unknown = null
  address = ''
  constructor() {
    super()
    FakeRequest.last = this
  }
  open(_: string, target: string) {
    this.address = target
  }
  setRequestHeader() {}
  send() {}
  abort() {
    this.dispatchEvent(new Event('abort'))
  }
  sent(loaded: number) {
    act(() => void this.upload.dispatchEvent(new ProgressEvent('progress', { loaded })))
  }
  answer({ status = 201, body }: { status?: number; body: unknown }) {
    this.status = status
    this.response = body
    act(() => void this.dispatchEvent(new Event('load')))
  }
}

describe('uploading a file', () => {
  beforeEach(() => {
    vi.stubGlobal('XMLHttpRequest', FakeRequest)
    fakeApi({
      'GET /projects/source-options': () => ({ body: sourceOptions }),
      'GET /projects': () => list(),
      [`GET ${address}`]: () => ({ body: project }),
    })
  })

  async function choose(name = 'Interview.mp4', size = 1000) {
    const router = renderApp('/new')
    const input = await screen.findByLabelText(/Drop a video here/)
    await waitFor(() => expect(input).toBeEnabled())
    await userEvent.upload(input, new File(['x'.repeat(size)], name), { applyAccept: false })
    return router
  }

  it('shows progress, then opens the project', async () => {
    const router = await choose()
    FakeRequest.last.sent(250)
    expect(await screen.findByText('25%')).toBeVisible()
    FakeRequest.last.sent(1000)
    expect(await screen.findByText('Checking the video')).toBeVisible()
    FakeRequest.last.answer({ body: project })
    expect(await screen.findByRole('heading', { name: 'Interview' })).toBeVisible()
    expect(router.state.location.pathname).toBe(address)
  })

  it('continues while you look at another page', async () => {
    await choose()
    FakeRequest.last.sent(500)
    await userEvent.click(screen.getAllByRole('link', { name: 'Projects' })[0]!)
    const status = await screen.findAllByRole('link', { name: /Uploading, 50%/ })
    expect(status[0]).toBeVisible()
    FakeRequest.last.answer({ body: project })
    const done = await screen.findAllByRole('link', { name: /Upload finished/ })
    expect(done[0]).toHaveAttribute('href', address)
  })

  it('can be cancelled', async () => {
    await choose()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(await screen.findByLabelText(/Drop a video here/)).toBeEnabled()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('refuses a wrong file without sending it', async () => {
    const send = vi.spyOn(FakeRequest.prototype, 'send')
    await choose('notes.pdf')
    expect(await screen.findByRole('alert')).toHaveTextContent('.pdf is not supported')
    expect(send).not.toHaveBeenCalled()
  })

  it('offers two ways on for a video you already have', async () => {
    await choose()
    FakeRequest.last.answer(
      failure(409, 'duplicate_video', 'You already added this video.', { project_id: project.id }),
    )
    const notice = await screen.findByRole('alert')
    expect(within(notice).getByRole('link', { name: 'Open that project' })).toHaveAttribute(
      'href',
      address,
    )
    await userEvent.click(within(notice).getByRole('button', { name: 'Add it again' }))
    expect(FakeRequest.last.address).toContain('allow_duplicate=true')
  })
})

describe('pasting a link', () => {
  it('needs your confirmation, and explains a refusal', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    fakeApi({
      'GET /projects/source-options': () => ({ body: sourceOptions }),
      'POST /projects/import-link': (body) => {
        sent.push(body)
        return failure(422, 'playlist_link', 'This link is a playlist.')
      },
    })
    renderApp('/new')
    await user.click(await screen.findByRole('radio', { name: 'YouTube link' }))
    await user.type(screen.getByLabelText('Link of the video'), 'https://youtu.be/x')
    const button = screen.getByRole('button', { name: 'Add this video' })
    expect(button).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /This is my own video/ }))
    await user.click(screen.getByRole('radio', { name: '30 to 90 s' }))
    await user.click(button)
    expect(await screen.findByRole('alert')).toHaveTextContent('This link is a playlist.')
    expect(sent).toEqual([
      {
        url: 'https://youtu.be/x',
        title: '',
        max_height: 1080,
        rights_confirmed: true,
        allow_duplicate: false,
        language: 'auto',
        speaker_count: null,
        find_clips: { min_seconds: 30, max_seconds: 90, wanted: 10, topic: '' },
      },
    ])
  })

  it('disappears when links are switched off', async () => {
    fakeApi({
      'GET /projects/source-options': () => ({
        body: { ...sourceOptions, youtube_links_enabled: false },
      }),
    })
    renderApp('/new')
    await screen.findByLabelText(/Drop a video here/)
    await waitFor(() =>
      expect(screen.queryByRole('radio', { name: 'YouTube link' })).not.toBeInTheDocument(),
    )
  })
})

describe('project page', () => {
  it('plays the preview and shows the facts', async () => {
    fakeApi({ [`GET ${address}`]: () => ({ body: project }) })
    renderApp(address)
    const player = await screen.findByLabelText('Preview of Interview')
    expect(player).toHaveAttribute('src', '/api/v1/media/preview/file')
    expect(screen.getByText('29.97 per second')).toBeVisible()
    expect(screen.getByRole('link', { name: 'Download: Original video' })).toHaveAttribute(
      'href',
      '/api/v1/media/source/file?download=true',
    )
  })

  it('explains a failure and tries again', async () => {
    let current = makeProject({
      status: 'failed',
      preview_id: null,
      error_message: 'The disk is full.',
    })
    fakeApi({
      [`GET ${address}`]: () => ({ body: current }),
      [`POST ${address}/prepare`]: () => {
        current = makeProject({ status: 'processing', preview_id: null })
        return { status: 202, body: current }
      },
    })
    renderApp(address)
    expect(await screen.findByRole('alert')).toHaveTextContent('The disk is full.')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText(/The player appears here/)).toBeVisible()
  })

  it('renames a project', async () => {
    let current = project
    fakeApi({
      [`GET ${address}`]: () => ({ body: current }),
      [`PATCH ${address}`]: (body) => {
        current = makeProject(body as Partial<ProjectDetail>)
        return { body: current }
      },
    })
    renderApp(address)
    await userEvent.click(await screen.findByRole('button', { name: 'Rename' }))
    // The old name is selected, so typing replaces it.
    await userEvent.keyboard('Better name{Enter}')
    expect(await screen.findByRole('heading', { name: 'Better name' })).toBeVisible()
  })

  it('deletes only after you confirm', async () => {
    const calls = fakeApi({
      [`GET ${address}`]: () => ({ body: project }),
      [`DELETE ${address}`]: () => ({ body: null }),
      'GET /projects': () => list(),
    })
    const router = renderApp(address)
    await userEvent.click(await screen.findByRole('button', { name: 'Delete' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Keep it' }))
    expect(calls).not.toContain(`DELETE ${address}`)
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Delete project' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/projects'))
    expect(calls).toContain(`DELETE ${address}`)
  })
})

describe('processing queue', () => {
  it('shows running steps first and repeats a failed one', async () => {
    const base = { project_id: project.id, project_title: 'Interview' }
    const running = makeJob({ ...base, id: '1', label: 'Make the preview', status: 'processing' })
    const waiting = makeJob({ ...base, id: '2', label: 'Extract the sound' })
    const failed = makeJob({
      ...base,
      id: '3',
      label: 'Choose a picture',
      status: 'failed',
      error_code: 'disk_full',
      error_message: 'The disk is full.',
      started_at: '2026-12-23T12:00:00Z',
      finished_at: '2026-12-23T12:01:23Z',
    })
    let jobs = [waiting, running]
    const calls = fakeApi({
      'GET /jobs': () => ({ body: { items: jobs, total: jobs.length } }),
      'POST /jobs/3/retry': () => ({ body: { ...failed, status: 'pending' } }),
    })
    renderApp('/queue')
    const rows = within(await screen.findByRole('list', { name: 'Steps' })).getAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('Make the preview for Interview')

    jobs = [failed]
    await userEvent.click(screen.getByRole('radio', { name: 'Stopped' }))
    expect(await screen.findByText('The disk is full.')).toBeVisible()
    expect(screen.getByText(/^Stopped after 1:23, CPU worker/)).toBeVisible()
    await userEvent.click(screen.getByText('Details for a closer look'))
    expect(screen.getByText('disk_full')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(calls).toContain('POST /jobs/3/retry'))
  })
})
