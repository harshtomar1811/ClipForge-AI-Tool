import type { Page } from '@playwright/test'

import { expect, moveSlider, openEditor, readPreview, test, type Choices } from './helpers.ts'

type Rows = { top: number; bottom: number }

/** The first and the last row with a difference between two pictures, as parts of the height. */
function findRows(page: Page, a: string, b: string, from: number, to: number) {
  return page.evaluate(
    async ([a, b, from, to]) => {
      const [WIDTH, HEIGHT] = [540, 960]
      const read = async (address: string) => {
        const image = new Image()
        image.src = address
        await image.decode()
        const canvas = new OffscreenCanvas(WIDTH, HEIGHT)
        const painter = canvas.getContext('2d')!
        painter.imageSmoothingQuality = 'high'
        painter.drawImage(image, 0, 0, WIDTH, HEIGHT)
        return painter.getImageData(0, 0, WIDTH, HEIGHT).data
      }
      const [first, second] = [await read(a), await read(b)]
      const rows: number[] = []
      for (let y = Math.round(from * HEIGHT); y < to * HEIGHT; y += 1) {
        let different = 0
        for (let x = 0; x < WIDTH; x += 1) {
          const at = 4 * (y * WIDTH + x)
          const change = Math.max(
            ...[0, 1, 2].map((colour) => Math.abs(first[at + colour]! - second[at + colour]!)),
          )
          if (change > 70) different += 1
        }
        if (different > 4) rows.push(y)
      }
      return { top: rows[0]! / HEIGHT, bottom: rows.at(-1)! / HEIGHT }
    },
    [a, b, from, to] as const,
  )
}

const TIMES = [500, 3_500, 6_300]
const STYLES: [string, Partial<Choices>][] = [
  ['bold', { captions: 'bold' }],
  ['calm', { captions: 'calm' }],
  ['spotlight', { captions: 'spotlight' }],
]

for (const [name, changes] of STYLES) {
  test(`captions in the style ${name} stand where FFmpeg draws them`, async ({ page, clip }) => {
    const { choices } = await clip.read()
    const wanted = { ...choices, ...changes, headline_seconds: 0 }
    await clip.save(wanted)
    const plain = { ...wanted, captions: null, headline: '' }
    await openEditor(page, clip)
    await page.evaluate(() => document.fonts.ready)
    for (const time of TIMES) {
      await moveSlider(page.getByLabel('Position in the clip'), time)
      const [exact, empty] = [await clip.picture(wanted, time), await clip.picture(plain, time)]
      for (const [part, from, to] of [
        ['headline', 0.06, 0.28],
        // Below the mouths, which move from one picture to the next.
        ['captions', 0.58, 0.85],
      ] as const) {
        const target: Rows = await findRows(page, exact, empty, from, to)
        await expect
          .poll(async () => {
            const shown: Rows = await findRows(page, await readPreview(page), empty, from, to)
            return Math.max(
              Math.abs(shown.top - target.top),
              Math.abs(shown.bottom - target.bottom),
            )
          }, `${part} at ${time} ms`)
          // The manual allows 2% of the height.
          .toBeLessThan(0.01)
      }
    }
  })
}

test('the exact picture appears on top, and disappears when the clip plays', async ({
  page,
  clip,
}) => {
  await openEditor(page, clip)
  await page.getByRole('button', { name: 'Exact picture' }).click()
  const exact = page.getByRole('img', { name: /The finished clip at/ })
  await expect(exact).toBeVisible()
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect(exact).toBeHidden()
})
