import {
  expect,
  test as base,
  type APIRequestContext,
  type Locator,
  type Page,
} from '@playwright/test'

import type { components } from '../src/api/schema.ts'

type Schemas = components['schemas']
export type ClipEdit = Schemas['ClipEdit']
export type Choices = Schemas['EditChoices']
export type Plan = Schemas['PlanRead']

const API = '/api/v1'

/** The answer of the API as the page gets it. Fails with the message of the backend. */
async function answer<Result>(response: Awaited<ReturnType<APIRequestContext['get']>>) {
  expect(response.ok(), `${response.url()}: ${await response.text()}`).toBe(true)
  return (await response.json()) as Result
}

/** A clip with the saved edit behind the page. Every test has a project of its own. */
export class TestClip {
  readonly project_id: string
  readonly id: string
  private readonly request: APIRequestContext

  constructor(request: APIRequestContext, ids: { project_id: string; clip_id: string }) {
    this.request = request
    this.project_id = ids.project_id
    this.id = ids.clip_id
  }

  get address() {
    return `/clips/${this.project_id}/${this.id}/edit`
  }

  async read() {
    return answer<ClipEdit>(await this.request.get(`${API}/clips/${this.id}`))
  }

  async plan(choices: Choices) {
    return answer<Plan>(await this.request.post(`${API}/clips/${this.id}/plan`, { data: choices }))
  }

  /** One exact picture of the finished clip, as FFmpeg draws it. */
  async picture(choices: Choices, timeMs: number) {
    const response = await this.request.post(`${API}/clips/${this.id}/preview-frame`, {
      data: { choices, time_ms: timeMs },
    })
    expect(response.ok()).toBe(true)
    return `data:image/jpeg;base64,${(await response.body()).toString('base64')}`
  }

  async save(choices: Choices, editor = 'another tab') {
    const { revision } = await this.read()
    const data = { choices, revision, editor }
    return answer(await this.request.put(`${API}/clips/${this.id}/draft`, { data }))
  }
}

const EXPECTED = [
  // A refused request is a normal answer in some tests, and they check it themselves.
  'Failed to load resource',
  // Firefox, when a test opens the next page while a font is on its way: NS_BINDING_ABORTED.
  'status=2152398850',
]

const pause = (milliseconds: number) => new Promise((done) => setTimeout(done, milliseconds))

/** Asks again when Windows was too busy to connect. Nothing was sent then. See dev/patientAgent. */
async function patiently<Result>(ask: () => Promise<Result>) {
  for (const milliseconds of [100, 300, 900]) {
    try {
      return await ask()
    } catch (error) {
      if (!String(error).includes('connect ETIMEDOUT')) throw error
      await pause(milliseconds)
    }
  }
  return ask()
}

export const test = base.extend<{ clip: TestClip; problems: string[] }>({
  request: async ({ request }, provide) => {
    for (const method of ['get', 'post', 'put'] as const) {
      const ask = request[method].bind(request)
      request[method] = (...options) => patiently(() => ask(...options))
    }
    await provide(request)
  },
  clip: async ({ request }, provide) => {
    const ids = await answer<{ project_id: string; clip_id: string }>(
      await request.post(`${API}/test/project`),
    )
    await provide(new TestClip(request, ids))
  },
  /** Every error in the console makes the test fail, also if nobody looks for it. */
  problems: [
    async ({ page }, provide) => {
      const problems: string[] = []
      const note = (text: string) => {
        if (!EXPECTED.some((expected) => text.includes(expected))) problems.push(text)
      }
      // Firefox reports the same thing sometimes here, and sometimes there.
      page.on('pageerror', (error) => note(String(error)))
      page.on('console', (message) => {
        if (message.type() === 'error') note(message.text())
      })
      await provide(problems)
      expect(problems).toEqual([])
    },
    { auto: true },
  ],
})

export { expect }

/** Opens the editor and waits until everything is there, also the video. */
export async function openEditor(page: Page, clip: TestClip, query = '') {
  await page.goto(clip.address + query)
  await expect(page.getByText('Saved', { exact: true })).toBeVisible()
  await waitForPicture(page)
}

const CANVAS = 'section[aria-label="Preview"] canvas'

export async function waitForPicture(page: Page) {
  await expect
    .poll(() =>
      page.locator(CANVAS).evaluate((canvas: HTMLCanvasElement) => {
        const { width, height } = canvas
        const data = canvas.getContext('2d')?.getImageData(width / 2, height / 2, 1, 1).data
        return data ? data[3]! : 0
      }),
    )
    .toBe(255)
}

/** What the preview shows right now. */
export function readPreview(page: Page) {
  return page.locator(CANVAS).evaluate((canvas: HTMLCanvasElement) => canvas.toDataURL('image/png'))
}

export function word(page: Page, text: string, index = 0) {
  return page
    .getByRole('listbox', { name: 'Words' })
    .getByRole('option', { name: new RegExp(`^${text}(,.*)?$`) })
    .nth(index)
}

export async function isSaved(page: Page) {
  await expect(page.getByText('Saved', { exact: true })).toBeVisible()
}

/** How long the finished clip will be, in seconds, as the page says. */
export async function shownLength(page: Page) {
  const text = await page.getByLabel('Position in the clip').getAttribute('max')
  return Number(text) / 1000
}

/** Types like a person: select what is there, and write over it. */
export async function typeInto(field: Locator, text: string) {
  await field.click()
  await field.press('ControlOrMeta+a')
  if (text === '') await field.press('Delete')
  else await field.pressSequentially(text)
  await expect(field).toHaveValue(text)
}

/** Moves a slider to a value, and tells the page about it like a real one. */
export async function moveSlider(slider: Locator, value: number) {
  await slider.evaluate((element, wanted) => {
    const input = element as HTMLInputElement
    const { set } = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!
    set!.call(input, String(wanted))
    input.dispatchEvent(new Event('input', { bubbles: true }))
  }, value)
}
