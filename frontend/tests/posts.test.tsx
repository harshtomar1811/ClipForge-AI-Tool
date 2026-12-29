import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { RecentClip } from '@/api/editor'
import type { Account, Platform, PostDetail } from '@/api/social'
import { countLetters, dayOf, suggestTime } from '@/features/posts/describe'
import { weeksOf } from '@/features/posts/PostCalendar'
import { fakeApi, renderApp } from './helpers'

const platforms: Platform[] = [
  {
    name: 'youtube',
    title: 'YouTube',
    can_connect: false,
    missing: [],
    redirect: '',
    is_limited: false,
    longest_title: 100,
    longest_text: 5_000,
    counts_bytes: true,
    most_tags: null,
    upload_page: 'https://www.youtube.com/upload',
  },
  {
    name: 'instagram',
    title: 'Instagram',
    can_connect: true,
    missing: [],
    redirect: 'http://localhost:8000/api/v1/oauth/instagram/callback',
    is_limited: false,
    longest_title: 0,
    longest_text: 2_200,
    counts_bytes: false,
    most_tags: 30,
    upload_page: 'https://www.instagram.com/',
  },
  {
    name: 'tiktok',
    title: 'TikTok',
    can_connect: true,
    missing: ['CLIPFORGE_TIKTOK_CLIENT_KEY'],
    redirect: 'http://127.0.0.1:8000/api/v1/oauth/tiktok/callback',
    is_limited: true,
    longest_title: 0,
    longest_text: 2_200,
    counts_bytes: false,
    most_tags: null,
    upload_page: 'https://www.tiktok.com/upload',
  },
]

const account: Account = {
  id: 'account',
  platform: 'instagram',
  name: 'harsh.clips',
  display_name: 'Harsh Clips',
  problem: '',
  connected_at: '2026-12-29T08:00:00Z',
  verified_at: null,
  planned_posts: 2,
}

const render: NonNullable<PostDetail['render']> = {
  id: 'render',
  clip_id: 'clip',
  project_id: 'project',
  title: 'Why 412 loaves?',
  version: 1,
  width: 1080,
  height: 1920,
  frame_rate: 25,
  quality: 'fast',
  status: 'completed',
  progress: 1,
  message: 'Finished',
  error_message: null,
  job_id: null,
  size_bytes: 1_000_000,
  duration_ms: 31_000,
  report: null,
  created_at: '2026-12-29T08:00:00Z',
  finished_at: '2026-12-29T08:01:00Z',
}

const clip: RecentClip = {
  id: 'clip',
  project_id: 'project',
  project_title: 'Bakery',
  title: 'Why 412 loaves?',
  length_ms: 31_000,
  is_framed: true,
  is_edited: true,
  changed_at: '2026-12-29T08:00:00Z',
  picture: '/picture',
  render,
}

function makePost(changes: Partial<PostDetail> = {}): PostDetail {
  return {
    id: 'post',
    platform: 'instagram',
    account_id: 'account',
    account_name: 'harsh.clips',
    by_hand: false,
    clip_title: 'Why 412 loaves?',
    render,
    picture: '/picture',
    title: '',
    text: 'Fresh bread',
    options: {
      share_to_feed: true,
      cover_ms: 0,
      is_ai_generated: false,
      privacy: '',
      allow_comments: false,
      allow_duets: false,
      allow_stitches: false,
      promotes_own_brand: false,
      is_paid_partnership: false,
    },
    status: 'draft',
    due_at: null,
    time_zone: 'UTC',
    published_at: null,
    link: '',
    content: 'fingerprint',
    problems: [],
    warnings: [],
    needs_rights: false,
    can_change: true,
    progress: null,
    problem: '',
    problem_code: '',
    trouble: null,
    next_at: null,
    created_at: '2026-12-29T08:00:00Z',
    events: [],
    ...changes,
  }
}

function answers(changes: Parameters<typeof fakeApi>[0] = {}) {
  return fakeApi({
    'GET /platforms': () => ({ body: platforms }),
    'GET /accounts': () => ({ body: [account] }),
    'GET /posts': () => ({ body: [] }),
    'GET /clips': () => ({ body: [clip] }),
    'GET /renders/render': () => ({ body: render }),
    ...changes,
  })
}

describe('connected accounts', () => {
  it('says what is missing, and why YouTube is different', async () => {
    answers()
    renderApp('/accounts')
    const tiktok = await screen.findByRole('region', { name: 'TikTok' })
    expect(within(tiktok).getByText('CLIPFORGE_TIKTOK_CLIENT_KEY=')).toBeVisible()
    expect(within(tiktok).getByText(/127.0.0.1:8000.*callback/)).toBeVisible()
    expect(within(tiktok).queryByRole('button', { name: /^Connect/ })).toBeNull()
    const youtube = screen.getByRole('region', { name: 'YouTube' })
    expect(within(youtube).getByText('You upload these posts yourself.')).toBeVisible()
    const instagram = screen.getByRole('region', { name: 'Instagram' })
    expect(within(instagram).getByText(/Not proven yet/)).toBeVisible()
  })

  it('warns before disconnecting, and is honest if the platform did not confirm it', async () => {
    let accounts = [account]
    answers({
      'GET /accounts': () => ({ body: accounts }),
      'DELETE /accounts/account': () => {
        accounts = []
        return { body: { is_revoked: false, changed_posts: 2 } }
      },
    })
    renderApp('/accounts')
    await userEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))
    const question = screen.getByRole('alertdialog')
    expect(question).toHaveTextContent('2 planned posts become drafts')
    await userEvent.click(within(question).getByRole('button', { name: 'Disconnect' }))
    expect(await screen.findByText(/did not confirm it, so also remove your app/)).toBeVisible()
  })
})

describe('writing a post', () => {
  it('approves exactly what the backend has saved', async () => {
    let saved: unknown
    let approval: Record<string, unknown> = {}
    answers({
      'POST /posts': (body) => {
        saved = body
        return { status: 201, body: makePost({ text: 'As the backend saved it' }) }
      },
      'POST /posts/post/approve': (body) => {
        approval = body as typeof approval
        return { body: makePost({ status: 'planned', can_change: false }) }
      },
      'GET /posts/post': () => ({ body: makePost({ status: 'planned', can_change: false }) }),
    })
    renderApp('/posts/new?render=render&platform=instagram')
    await userEvent.type(await screen.findByLabelText('Text'), 'Fresh bread')
    await userEvent.click(screen.getByRole('button', { name: 'Look at it and approve' }))
    const review = await screen.findByRole('dialog')
    expect(saved).toMatchObject({
      platform: 'instagram',
      account_id: 'account',
      render_id: 'render',
      text: 'Fresh bread',
    })
    expect(within(review).getByText('As the backend saved it')).toBeVisible()
    expect(approval).toEqual({})
    await userEvent.click(within(review).getByRole('button', { name: 'Approve and plan' }))
    await waitFor(() => expect(approval.content).toBe('fingerprint'))
    expect(approval.local_time).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/)
    expect(approval.time_zone).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone)
    expect(await screen.findByText(/This computer must be on/)).toBeVisible()
  })

  it('cannot be approved with a problem', async () => {
    answers({
      'POST /posts': () => ({ status: 201, body: makePost({ problems: ['It is in 4K.'] }) }),
    })
    renderApp('/posts/new?render=render&platform=instagram')
    await userEvent.click(await screen.findByRole('button', { name: 'Look at it and approve' }))
    const review = await screen.findByRole('dialog')
    expect(within(review).getByRole('alert')).toHaveTextContent('It is in 4K.')
    expect(within(review).getByRole('button', { name: 'Approve and plan' })).toBeDisabled()
  })

  it('keeps what you chose when you go back from the review', async () => {
    const saved = makePost()
    let changes = 0
    answers({
      'POST /posts': () => ({ status: 201, body: saved }),
      'GET /posts/post': () => ({ body: saved }),
      'PUT /posts/post': () => {
        changes += 1
        return { body: saved }
      },
    })
    const router = renderApp('/posts/new?render=render&platform=instagram')
    await userEvent.click(await screen.findByRole('radio', { name: 'Now' }))
    await userEvent.click(screen.getByRole('button', { name: 'Look at it and approve' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Change something' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/posts/post'))
    expect(screen.getByRole('radio', { name: 'Now' })).toBeChecked()
    // The second time, the same post is changed. No second one appears.
    await userEvent.click(screen.getByRole('button', { name: 'Look at it and approve' }))
    expect(await screen.findByRole('button', { name: 'Approve and post now' })).toBeEnabled()
    expect(changes).toBe(1)
  })

  it('asks for your rights if the video came from a link', async () => {
    answers({
      'POST /posts': () => ({ status: 201, body: makePost({ needs_rights: true }) }),
    })
    renderApp('/posts/new?render=render&platform=instagram')
    await userEvent.click(await screen.findByRole('button', { name: 'Look at it and approve' }))
    const button = await screen.findByRole('button', { name: 'Approve and plan' })
    expect(button).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox', { name: /I own this video/ }))
    expect(button).toBeEnabled()
  })

  it('takes the export that you clicked, also if it is an old one', async () => {
    const old = { ...render, id: 'old', height: 3840 }
    answers({ 'GET /renders/old': () => ({ body: old }) })
    renderApp('/posts/new?render=old&platform=instagram')
    expect(await screen.findByLabelText('Video')).toHaveDisplayValue(/4K/)
    expect(screen.getByRole('button', { name: 'Look at it and approve' })).toBeEnabled()
  })

  it('still opens if this export was deleted', async () => {
    answers({ 'GET /renders/gone': () => ({ status: 404, body: null }) })
    renderApp('/posts/new?render=gone')
    expect(await screen.findByLabelText('Video')).toHaveDisplayValue('Choose a finished clip')
  })

  it('offers nothing without a finished clip', async () => {
    answers({ 'GET /clips': () => ({ body: [{ ...clip, render: null }] }) })
    renderApp('/posts/new')
    expect(await screen.findByText('No finished clip yet')).toBeVisible()
  })
})

describe('the state of a post', () => {
  it('lets you decide when the platform gave no answer', async () => {
    let sent: unknown
    const unclear = makePost({
      status: 'unclear',
      can_change: false,
      problem: 'Instagram does not say if this post exists. Open Instagram and look.',
    })
    answers({
      'GET /posts/post': () => ({ body: unclear }),
      'GET /posts': () => ({ body: [unclear] }),
      'POST /posts/post/finish': (body) => {
        sent = body
        return { body: makePost() }
      },
    })
    renderApp('/posts/post')
    expect(await screen.findByText(/then it could appear twice/)).toBeVisible()
    // Also on every other page, the menu says that something waits.
    expect(
      screen.getAllByRole('link', { name: 'Scheduled posts, 1 waits for you' })[0],
    ).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'No, it is not there' }))
    expect(sent).toEqual({ exists: false, link: '' })
  })

  it('explains a missed post and offers a new time', async () => {
    const missed = makePost({
      status: 'missed',
      problem: 'ClipForge was not running at this time.',
      due_at: '2026-12-01T08:00:00Z',
    })
    answers({ 'GET /posts/post': () => ({ body: missed }) })
    renderApp('/posts/post')
    expect(await screen.findByRole('alert')).toHaveTextContent('Nothing was published')
    const field = screen.getByLabelText<HTMLInputElement>(/Date and time/)
    expect(new Date(field.value).getTime()).toBeGreaterThan(Date.now())
  })

  it('never makes a link out of something that is not one', async () => {
    const post = makePost({ status: 'published', can_change: false, link: '' })
    answers({ 'GET /posts/post': () => ({ body: post }) })
    renderApp('/posts/post')
    expect(await screen.findByText(/gave no link/)).toBeVisible()
  })
})

describe('small helpers', () => {
  it('count letters as the backend does', () => {
    const [youtube, instagram, tiktok] = platforms as [Platform, Platform, Platform]
    expect(countLetters(youtube, 'नमस्ते')).toBe(18)
    expect(countLetters(instagram, 'नमस्ते')).toBe(6)
    expect(countLetters(tiktok, 'ok🎉')).toBe(4)
    expect(countLetters(instagram, 'ok🎉')).toBe(3)
  })

  it('show whole weeks from Monday to Sunday', () => {
    const weeks = weeksOf(2026, 11)
    expect(weeks).toHaveLength(5)
    expect(weeks[0]![0]!.getDate()).toBe(30)
    expect(weeks.at(-1)!.at(-1)!.getDate()).toBe(3)
    for (const week of weeks) expect(week[0]!.getDay()).toBe(1)
    // February 2027 begins on a Monday and has exactly four weeks.
    expect(weeksOf(2027, 1)).toHaveLength(4)
  })

  it('put a post on the day of your clock', () => {
    const late = new Date(2026, 11, 30, 23, 30)
    expect(dayOf(makePost({ due_at: late.toISOString() }))).toBe('2026-12-30')
    expect(dayOf(makePost())).toBeNull()
    expect(suggestTime(new Date(2026, 11, 31, 23, 10))).toBe('2027-01-02T00:00')
  })
})
