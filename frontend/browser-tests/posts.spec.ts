import type { Page } from '@playwright/test'

import { expect, test, typeInto } from './helpers.ts'

// Accounts belong to everybody, unlike the projects of the other tests.
test.describe.configure({ mode: 'serial' })
test.use({ timezoneId: 'Asia/Kolkata' })

const API = '/api/v1'

async function connect(page: Page, platform: string) {
  await page.goto('/accounts')
  const card = page.getByRole('region', { name: platform })
  await card.getByRole('button', { name: /^Connect/ }).click()
  // Away to the page of the platform, and back again.
  await expect(page.getByText(`${platform} is connected.`)).toBeVisible()
  await expect(card.getByText('@harsh.clips')).toBeVisible()
}

async function finished(page: Page, clipId: string) {
  const answer = await page.request.post(`${API}/test/finished?clip_id=${clipId}`)
  return ((await answer.json()) as { render_id: string }).render_id
}

test('a clip is connected, planned, and published by itself', async ({ page, clip }) => {
  await connect(page, 'Instagram')
  const render = await finished(page, clip.id)
  await page.goto(`/posts/new?render=${render}&platform=instagram`)
  const text = `Fresh bread ${clip.id}`
  await typeInto(page.getByLabel('Text'), text)

  // Eight in the evening in India.
  const day = new Date(Date.now() + 3 * 86_400_000).toISOString().slice(0, 10)
  await page.getByLabel(/Date and time/).fill(`${day}T20:00`)
  await page.getByRole('button', { name: 'Look at it and approve' }).click()
  const review = page.getByRole('dialog')
  await expect(review.getByText(text)).toBeVisible()
  await expect(review.getByText(/20:00 \(Asia\/(Kolkata|Calcutta)\)/)).toBeVisible()
  await review.getByRole('button', { name: 'Approve and plan' }).click()
  await expect(page.getByText(/This computer must be on/)).toBeVisible()
  const id = page.url().split('/').at(-1)!
  const post = (await (await page.request.get(`${API}/posts/${id}`)).json()) as { due_at: string }
  expect(post.due_at).toBe(`${day}T14:30:00Z`)

  // The same moment in the calendar, and after a reload.
  await page.goto('/posts?view=calendar')
  if (new Date().getMonth() !== new Date(day).getMonth()) {
    await page.getByRole('button', { name: 'Next month' }).click()
  }
  await page.getByRole('link', { name: new RegExp(`20:00 Instagram: ${text}`) }).click()

  // You change your mind: now.
  await page.getByRole('button', { name: 'Take it back to change it' }).click()
  await page.getByText('Now', { exact: true }).click()
  await page.getByRole('button', { name: 'Look at it and approve' }).click()
  await page.getByRole('button', { name: 'Approve and post now' }).click()
  const link = page.getByRole('link', { name: /instagram.com\/reel/ })
  await expect(link).toBeVisible({ timeout: 30_000 })
  await expect(link).toHaveAttribute('rel', 'noreferrer')
  await expect(page.getByText('The post is published.')).toBeVisible()
})

test('TikTok gets nothing that you did not choose', async ({ page, clip }) => {
  await connect(page, 'TikTok')
  const render = await finished(page, clip.id)
  await page.goto(`/posts/new?render=${render}&platform=tiktok`)
  const who = page.getByLabel('Who can see it')
  await expect(who).toHaveValue('')
  await expect(page.getByRole('checkbox', { name: 'Comment' })).not.toBeChecked()
  await expect(page.getByRole('checkbox', { name: /Duet/ })).toBeDisabled()
  await page.getByText('Now', { exact: true }).click()
  await page.getByRole('button', { name: 'Look at it and approve' }).click()
  await expect(page.getByRole('alert')).toContainText('Choose who can see the post.')
  await expect(page.getByRole('button', { name: 'Approve and post now' })).toBeDisabled()
  await page.getByRole('button', { name: 'Change something' }).click()

  await who.selectOption('Only me')
  await page.getByRole('button', { name: 'Look at it and approve' }).click()
  await expect(page.getByRole('link', { name: 'Music Usage Confirmation' })).toBeVisible()
  await page.getByRole('button', { name: 'Approve and post now' }).click()
  await expect(page.getByText(/TikTok gave no link/)).toBeVisible({ timeout: 30_000 })
})

test('a post for YouTube is ready to upload by hand', async ({ page, clip }) => {
  const render = await finished(page, clip.id)
  await page.goto(`/posts/new?render=${render}&platform=youtube`)
  await typeInto(page.getByLabel('Title'), 'Why 412 loaves?')
  await typeInto(page.getByLabel('Description'), 'Fresh bread')
  await page.getByText('Now', { exact: true }).click()
  await page.getByRole('button', { name: 'Look at it and approve' }).click()
  await page.getByRole('button', { name: 'Plan it' }).click()
  await expect(page.getByText('It is time to upload')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByRole('link', { name: /Scheduled posts, \d+ waits? for you/ })).toBeVisible(
    {
      timeout: 20_000,
    },
  )

  const waiting = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Download the video' }).click()
  expect((await waiting).suggestedFilename()).toMatch(/\.mp4$/)
  const text = await page.request.get(`${API}/posts/${page.url().split('/').at(-1)}/text`)
  expect(await text.text()).toContain('Why 412 loaves?\n\nFresh bread')

  await typeInto(page.getByLabel(/Paste the link/), 'https://youtu.be/abc')
  await page.getByRole('button', { name: 'I uploaded it' }).click()
  await expect(page.getByRole('link', { name: 'https://youtu.be/abc' })).toBeVisible()
})

test('the new pages fit on every screen', async ({ page }) => {
  for (const width of [1440, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: 900 })
    for (const address of ['/accounts', '/posts', '/posts?view=calendar', '/posts/new']) {
      await page.goto(address)
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      await page.waitForLoadState('networkidle')
      const extra = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )
      expect(extra, `${address} at ${width}`).toBeLessThanOrEqual(0)
    }
  }
})

test('disconnecting removes the account', async ({ page }) => {
  await page.goto('/accounts')
  const card = page.getByRole('region', { name: 'TikTok' })
  await card.getByRole('button', { name: 'Disconnect' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect' }).click()
  await expect(page.getByText('is disconnected, and TikTok confirmed it.')).toBeVisible()
  await expect(card.getByText('No account is connected.')).toBeVisible()
})
