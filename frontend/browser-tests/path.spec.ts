import {
  expect,
  isSaved,
  openEditor,
  shownLength,
  test,
  typeInto,
  waitForPicture,
} from './helpers.ts'

test('from a video on your disk to a finished clip, without a terminal', async ({
  page,
  request,
}) => {
  test.setTimeout(240_000)
  const samples = (await (await request.get('/api/v1/test/samples')).json()) as { talk: string }
  await page.goto('/')
  await page.getByRole('link', { name: 'New project' }).first().click()
  await page.getByText('10 to 30 s').click()
  await page.getByLabel(/Drop a video here/).setInputFiles(samples.talk)

  // Another test may have added this video before.
  const again = page.getByRole('button', { name: 'Add it again' })
  const steps = page.getByRole('region', { name: 'Preparation' }).or(page.getByText('Preparation'))
  await expect(again.or(steps).first()).toBeVisible({ timeout: 30_000 })
  if (await again.isVisible()) await again.click()

  // Prepared, written down, and searched for clips: everything by itself.
  const project = /\/projects\/([\w-]+)$/
  await expect(page).toHaveURL(project, { timeout: 30_000 })
  const id = project.exec(page.url())![1]!
  await expect(page.getByRole('link', { name: 'Open transcript' })).toBeVisible({ timeout: 90_000 })
  await page.goto(`/clips/${id}`)
  const accept = page.getByRole('button', { name: 'Accept' }).first()
  await expect(accept).toBeVisible({ timeout: 90_000 })
  await accept.click()
  await page.getByText(/^Accepted 1$/).click()

  await page.getByRole('button', { name: /^Frame / }).click()
  const edit = page.getByRole('link', { name: /^Edit / })
  await expect(edit).toBeVisible({ timeout: 90_000 })
  await edit.click()
  await waitForPicture(page)
  await typeInto(page.getByRole('textbox', { name: 'Headline' }), 'Made in the browser')
  await isSaved(page)
  await page.getByRole('button', { name: 'Export clip' }).click()
  await page.getByRole('button', { name: 'Export', exact: true }).click()
  const download = page.getByRole('link', { name: 'Download' })
  await expect(download).toBeVisible({ timeout: 120_000 })
  const waiting = page.waitForEvent('download')
  await download.click()
  expect((await waiting).suggestedFilename()).toMatch(/\.mp4$/)

  // The dashboard knows about it.
  await page.goto('/')
  await expect(page.getByRole('link', { name: /^Download / }).first()).toBeVisible()
})

test('a longer clip gets a frame for its new pieces', async ({ page, clip }) => {
  // On a slow computer without a graphics card, faces take their time.
  test.setTimeout(300_000)
  await openEditor(page, clip, '?tab=crop')
  const before = await shownLength(page)
  await page.getByRole('slider', { name: 'End of the clip' }).focus()
  for (let count = 0; count < 9; count += 1) await page.keyboard.press('ArrowRight')
  await expect(page.getByText('You made this clip longer.')).toBeVisible()
  await expect.poll(() => shownLength(page)).toBeGreaterThan(before + 1)
  await expect.poll(async () => (await clip.read()).plan!.parts.at(-1)!.layout).toBe('fit')
  await page.getByRole('button', { name: 'Frame the new pieces' }).click()
  await expect(page.getByLabel('Progress of the vertical frame')).toBeVisible()
  const { choices } = await clip.read()
  await expect
    .poll(async () => (await clip.read()).framed_end_ms, { timeout: 240_000 })
    .toBeGreaterThanOrEqual(choices.end_ms!)
  await expect(page.getByText('You made this clip longer.')).toBeHidden()
  // Now somebody looked: the page shows who is in the last part.
  await expect(page.getByText(/^Part \d of \d$/)).toBeVisible()
})

test('several clips are exported at once', async ({ page, clip }) => {
  test.setTimeout(150_000)
  await page.goto(`/clips/${clip.project_id}?view=accepted`)
  await page.getByRole('checkbox', { name: /^Choose / }).check()
  await page.getByRole('button', { name: 'Export 1 chosen' }).click()
  await expect(page.getByText('Exported', { exact: true })).toBeVisible({ timeout: 90_000 })
  await expect(page.getByRole('link', { name: /^Download / })).toBeVisible()
})
