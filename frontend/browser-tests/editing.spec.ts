import type { Page } from '@playwright/test'

import {
  expect,
  isSaved,
  moveSlider,
  openEditor,
  shownLength,
  test,
  typeInto,
  word,
} from './helpers.ts'

/** The place of the line that shows the current moment, in milliseconds of the video. */
async function shownMoment(page: Page) {
  const text = await page
    .getByRole('region', { name: 'Timeline' })
    .getByText(/in the video/)
    .textContent()
  const [, minutes, seconds] = /(\d+):([\d.]+) in the video/.exec(text!)!
  return Number(minutes) * 60_000 + Number(seconds) * 1000
}

test('playing jumps over everything that is cut out', async ({ page, clip }) => {
  const { plan } = await clip.read()
  await openEditor(page, clip)
  const cuts = plan!.cuts.filter((cut) => cut.is_on)
  expect(cuts.length).toBeGreaterThan(1)
  // One second before the first cut.
  await moveSlider(page.getByLabel('Position in the clip'), cuts[0]!.start_ms - 1_600 - 1_000)
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  const moments: number[] = []
  while (moments.length < 200 && (moments.at(-1) ?? 0) < cuts[0]!.end_ms + 1_000) {
    moments.push(await shownMoment(page))
    await page.waitForTimeout(20)
  }
  expect(moments.at(-1)).toBeGreaterThan(cuts[0]!.end_ms)
  const inside = moments.filter(
    (time) => time > cuts[0]!.start_ms + 150 && time < cuts[0]!.end_ms - 150,
  )
  expect(inside).toEqual([])
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
})

test('deleting words shortens the clip, and they can come back', async ({ page, clip }) => {
  await openEditor(page, clip)
  const before = await shownLength(page)
  // From "artificial" to "laptop.", with the mouse.
  await word(page, 'artificial').hover()
  await page.mouse.down()
  await word(page, 'laptop.').hover()
  await page.mouse.up()
  await expect(page.getByText('6 words')).toBeVisible()
  await page.keyboard.press('Delete')
  await expect(word(page, 'normal')).toHaveAccessibleName('normal, cut out')
  await expect.poll(() => shownLength(page)).toBeLessThan(before - 1.5)
  const shorter = await shownLength(page)

  // One word in the middle comes back.
  await word(page, 'normal').click()
  await page.getByRole('button', { name: 'Put back' }).click()
  await expect(word(page, 'normal')).toHaveAccessibleName('normal')
  await expect(word(page, 'laptop.')).toHaveAccessibleName('laptop., cut out')
  await expect.poll(() => shownLength(page)).toBeGreaterThan(shorter)

  await isSaved(page)
  const { choices } = await clip.read()
  expect(choices.removed).toHaveLength(2)
})

test('the borders snap to the gaps between words', async ({ page, clip }) => {
  await openEditor(page, clip)
  const start = page.getByRole('slider', { name: 'Start of the clip' })
  const box = (await start.boundingBox())!
  await page.mouse.move(box.x + 6, box.y + 40)
  await page.mouse.down()
  await page.mouse.move(box.x + 90, box.y + 40, { steps: 8 })
  await page.mouse.up()
  await isSaved(page)
  await expect.poll(async () => (await clip.read()).choices.start_ms).toBeGreaterThan(2_500)
  const { choices, plan } = await clip.read()
  // Never inside of a word: every caption still has all of its first word.
  const sentence = 'Welcome to the show. Today we talk about artificial intelligence'.split(' ')
  const first = plan!.captions[0]!.rows[0]![0]!.text
  expect(sentence.map((text) => text.replace('.', '').toUpperCase())).toContain(first)
  // One step back brings the whole drag back.
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect.poll(async () => (await clip.read()).choices.start_ms).toBe(1_600)
  expect(choices.start_ms).not.toBe(1_600)
})

test('sixty changes can be undone and done again', async ({ page, clip }) => {
  await openEditor(page, clip)
  const box = page.getByRole('checkbox', { name: /Capital letters/ })
  for (let count = 0; count < 60; count += 1) await box.click()
  const undo = page.getByRole('button', { name: 'Undo' })
  for (let count = 0; count < 60; count += 1) await undo.click()
  await expect(undo).toBeDisabled()
  await isSaved(page)
  const first = await clip.read()
  expect(first.choices.look).toBeNull()
  for (let count = 0; count < 59; count += 1) await page.keyboard.press('Control+Shift+Z')
  await expect(box).not.toBeChecked()
})

test('a reload in the middle of typing loses less than two seconds', async ({ page, clip }) => {
  await openEditor(page, clip)
  const field = page.getByRole('textbox', { name: 'Headline' })
  await typeInto(field, '')
  const letters = 'This headline is typed letter by letter and then the page is loaded again'
  const typed: { time: number; text: string }[] = []
  for (const letter of letters) {
    await field.press(letter === ' ' ? 'Space' : letter)
    typed.push({ time: Date.now(), text: await field.inputValue() })
    await page.waitForTimeout(60)
  }
  const stopped = Date.now()
  await page.reload()
  await isSaved(page)
  const kept = await page.getByRole('textbox', { name: 'Headline' }).inputValue()
  const lost = typed.find((step) => step.text.length > kept.length)
  expect(lost ? stopped - lost.time : 0).toBeLessThan(2_000)
})

test('another tab does not lose its work without a question', async ({ page, clip }) => {
  await openEditor(page, clip)
  const { choices } = await clip.read()
  const field = page.getByRole('textbox', { name: 'Headline' })
  const question = page.getByRole('alertdialog')
  // Autosave can answer in the middle of slow typing. Then the question covers the field, so
  // this only types, and looks afterwards at what has arrived.
  const type = async (text: string) => {
    await field.click()
    await field.press('ControlOrMeta+a')
    await field.pressSequentially(text)
    await expect(question).toContainText('changed in another tab')
  }

  await clip.save({ ...choices, headline: 'From the other tab' })
  await type('Here')
  await question.getByRole('button', { name: 'From the other tab' }).click()
  await expect(field).toHaveValue('From the other tab')

  await clip.save({ ...choices, headline: 'Again from there' }, 'a third tab')
  await type('Mine')
  await question.getByRole('button', { name: 'From here' }).click()
  await isSaved(page)
  const kept = await field.inputValue()
  expect('Mine').toContain(kept)
  expect(kept).not.toBe('')
  await expect.poll(async () => (await clip.read()).choices.headline).toBe(kept)
})

test('a changed layout can be undone as well', async ({ page, clip }) => {
  await openEditor(page, clip, '?tab=crop')
  await page.getByRole('button', { name: 'Whole picture' }).click()
  await expect(page.getByText('Your choice')).toBeVisible()
  await expect.poll(async () => (await clip.read()).plan!.parts[0]!.layout).toBe('fit')
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect.poll(async () => (await clip.read()).plan!.parts[0]!.layout).toBe('single')
  await expect(page.getByText('Automatic', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Redo' }).click()
  await expect.poll(async () => (await clip.read()).plan!.parts[0]!.layout).toBe('fit')
})

test('a style of your own is there for other clips', async ({ page, clip }) => {
  await openEditor(page, clip, '?tab=style')
  await page.getByRole('button', { name: 'Calm' }).click()
  await moveSlider(page.getByRole('slider', { name: /^Size/ }), 0.05)
  const name = `Mine ${Date.now()}`
  await typeInto(page.getByRole('textbox', { name: 'Name of the new style' }), name)
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByRole('button', { name })).toHaveAttribute('aria-pressed', 'true')
  await isSaved(page)
  const { choices, plan } = await clip.read()
  expect(choices.look).toBeNull()
  expect(plan!.style!.size).toBe(0.05)
  await page.getByRole('button', { name: 'Delete this style' }).click()
  await page.getByRole('button', { name: 'Delete style' }).click()
  await expect(page.getByRole('button', { name })).toHaveCount(0)
})

test('a wrong word is corrected without leaving the editor', async ({ page, clip }) => {
  await openEditor(page, clip)
  await word(page, 'great.').dblclick()
  const dialog = page.getByRole('dialog', { name: 'Correct this sentence' })
  await typeInto(dialog.getByRole('textbox'), 'That sounds wonderful.')
  await dialog.getByRole('button', { name: 'Save the correction' }).click()
  await expect(word(page, 'wonderful.')).toBeVisible()
  await expect
    .poll(async () => JSON.stringify((await clip.read()).plan!.captions))
    .toContain('WONDERFUL')
})
