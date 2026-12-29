import { expect, test, waitForPicture } from './helpers.ts'

const WIDTHS = [1440, 1024, 768, 390]

for (const width of WIDTHS) {
  test(`every page fits into ${width} pixels`, async ({ page, clip }) => {
    await page.setViewportSize({ width, height: width < 700 ? 844 : 900 })
    const pages = [
      ['/', 'Dashboard'],
      ['/new', 'New project'],
      ['/projects', 'Projects'],
      [`/projects/${clip.project_id}`, 'The show'],
      [`/projects/${clip.project_id}/transcript`, 'Transcript'],
      [`/clips/${clip.project_id}`, 'Generated clips'],
      [`/clips/${clip.project_id}?view=accepted`, 'Generated clips'],
      [`/clips/${clip.project_id}/${clip.id}`, 'What can a normal laptop really do?'],
      [clip.address, 'What can a normal laptop really do?'],
      ['/queue', 'Processing queue'],
      ['/system', 'System status'],
    ] as const
    for (const [address, title] of pages) {
      await page.goto(address)
      await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
      const tooWide = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )
      expect(tooWide, `${address} is wider than the window`).toBe(0)
    }
  })
}

test('the editor shows more on a wide screen, and enough on a phone', async ({ page, clip }) => {
  await page.setViewportSize({ width: 1024, height: 768 })
  await page.goto(clip.address)
  await waitForPicture(page)
  await expect(page.getByRole('region', { name: 'Timeline' })).toBeVisible()
  await expect(page.getByRole('listbox', { name: 'Words' })).toBeVisible()
  // Nothing of the editor is cut off at the bottom.
  const timeline = (await page.getByRole('region', { name: 'Timeline' }).boundingBox())!
  expect(timeline.y + timeline.height).toBeLessThanOrEqual(768 + 1)

  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByRole('region', { name: 'Timeline' })).toBeHidden()
  await waitForPicture(page)
  await page.getByRole('tab', { name: 'Export' }).click()
  await expect(page.getByRole('button', { name: 'Export', exact: true })).toBeVisible()
})

test('the preview is always 9 to 16, however large the window is', async ({ page, clip }) => {
  await page.goto(clip.address)
  await waitForPicture(page)
  for (const [width, height] of [
    [1440, 700],
    [1440, 900],
    [1920, 1200],
    [1024, 1100],
    [768, 1024],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width, height })
    await expect
      .poll(async () => {
        // Not boundingBox(): right after a new window size it is sometimes null.
        const ratio = await page
          .locator('section[aria-label="Preview"] canvas')
          .evaluate((canvas) => {
            const { width, height } = canvas.getBoundingClientRect()
            return width / height
          })
        return Math.abs(ratio - 9 / 16)
      }, `${width} x ${height}`)
      .toBeLessThan(0.005)
  }
})
