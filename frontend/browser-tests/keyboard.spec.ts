import type { Page } from '@playwright/test'

import { expect, isSaved, moveSlider, openEditor, test, typeInto, word } from './helpers.ts'

/** Press Tab until something has the focus. A trap or a missing stop makes this fail. */
async function tabTo(
  page: Page,
  name: string | RegExp,
  role: 'button' | 'slider' | 'textbox' | 'tab' | 'link' | 'option',
) {
  const target = page.getByRole(role, { name, exact: typeof name === 'string' }).first()
  for (let count = 0; count < 120; count += 1) {
    if (await target.evaluate((element) => element === document.activeElement)) return target
    await page.keyboard.press('Tab')
  }
  throw new Error(`The keyboard does not reach ${String(name)}`)
}

test('trimming, headline and export work without a mouse', async ({ page, clip }) => {
  test.setTimeout(240_000) // It exports a clip, and the processor also runs the browsers.
  await openEditor(page, clip)

  // Trim: two words later, then one picture earlier.
  const start = await tabTo(page, 'Start of the clip', 'slider')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  const snapped = Number(await start.getAttribute('aria-valuenow'))
  expect(snapped).toBeGreaterThan(1_700)
  await page.keyboard.press('Shift+ArrowLeft')
  await expect(start).toHaveAttribute('aria-valuenow', String(snapped - 40))

  // Cut two words out.
  await word(page, 'Today').focus()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Shift+ArrowRight')
  await page.keyboard.press('Delete')
  await expect(word(page, 'talk')).toHaveAccessibleName('talk, cut out')

  await tabTo(page, 'Captions', 'tab')
  await tabTo(page, 'Headline', 'textbox')
  await page.keyboard.press('Control+A')
  await page.keyboard.type('Typed with the keyboard')
  await isSaved(page)

  await page.keyboard.press('Shift+Tab')
  while (
    !(await page
      .getByRole('tab', { name: 'Captions' })
      .evaluate((tab) => tab === document.activeElement))
  ) {
    await page.keyboard.press('Shift+Tab')
  }
  await page.keyboard.press('End') // The last tab.
  await expect(page.getByRole('tab', { name: 'Export' })).toHaveAttribute('data-state', 'active')
  await tabTo(page, 'Export', 'button')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('link', { name: 'Download' })).toBeVisible({ timeout: 180_000 })
  await tabTo(page, 'Download', 'link')
  const waiting = page.waitForEvent('download')
  await page.keyboard.press('Enter')
  expect((await waiting).suggestedFilename()).toMatch(/\.mp4$/)

  const { choices, renders } = await clip.read()
  expect(choices.headline).toBe('Typed with the keyboard')
  expect(renders[0]!.status).toBe('completed')
})

test('keys for playing and trimming', async ({ page, clip }) => {
  await openEditor(page, clip)
  await page.locator('body').press('Space')
  await expect(page.getByRole('button', { name: 'Pause', exact: true })).toBeVisible()
  await page.locator('body').press('Space')
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeVisible()
  await moveSlider(page.getByLabel('Position in the clip'), 4_000)
  await page.locator('body').press('i')
  await isSaved(page)
  await expect.poll(async () => (await clip.read()).choices.start_ms).toBeGreaterThan(4_000)
  // In a text field, letters are only letters.
  const field = page.getByRole('textbox', { name: 'Headline' })
  await typeInto(field, 'io')
})
