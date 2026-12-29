import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { PartSnapshot } from '@/api/editor'
import type { Choices } from '@/api/exports'
import { Autosave, type SaveStatus } from '@/features/editor/autosave'
import type { Edit } from '@/features/editor/history'

const edit = (headline: string, parts: PartSnapshot[] | null = null): Edit => ({
  choices: { headline } as Choices,
  parts,
})

type Sent = { choices: Choices; revision: number; parts?: PartSnapshot[] }

function start(answer?: (sent: Sent, count: number) => Promise<number> | number) {
  const sent: Sent[] = []
  const states: SaveStatus[] = []
  const first = edit('')
  const autosave = new Autosave(
    async (draft) => {
      sent.push(draft)
      const revision = answer ? await answer(draft, sent.length) : draft.revision + 1
      return { revision, saved_at: '' }
    },
    first,
    5,
    (status) => states.push(status),
  )
  return { autosave, sent, states, first }
}

const texts = (sent: Sent[]) => sent.map((draft) => draft.choices.headline)

describe('saving by itself', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    return () => vi.useRealTimers()
  })

  it('waits for a short pause and saves only the newest state', async () => {
    const { autosave, sent, states } = start()
    for (const text of ['a', 'ab', 'abc']) {
      autosave.change(edit(text))
      await vi.advanceTimersByTimeAsync(100)
    }
    expect(sent).toEqual([])
    await vi.advanceTimersByTimeAsync(600)
    expect(texts(sent)).toEqual(['abc'])
    expect(sent[0]!.revision).toBe(5)
    expect(states).toEqual(['waiting', 'saving', 'saved'])
  })

  it('never waits for two seconds, however long you type', async () => {
    const { autosave, sent } = start()
    const begun = Date.now()
    const typed: number[] = []
    for (let count = 1; count <= 100; count += 1) {
      autosave.change(edit('x'.repeat(count)))
      typed.push(Date.now() - begun)
      await vi.advanceTimersByTimeAsync(80)
      const saved = sent.at(-1)?.choices.headline.length ?? 0
      const oldestUnsaved = typed[saved] ?? Date.now() - begun
      expect(Date.now() - begun - oldestUnsaved).toBeLessThan(2_000)
    }
    expect(sent.length).toBeGreaterThan(3)
    // Every save knows the number of the one before.
    expect(sent.map((draft) => draft.revision)).toEqual(sent.map((_, index) => 5 + index))
  })

  it('sends one request at a time', async () => {
    let finish: (revision: number) => void = () => {}
    const { autosave, sent } = start(() => new Promise((resolve) => (finish = resolve)))
    autosave.change(edit('a'))
    await vi.advanceTimersByTimeAsync(600)
    autosave.change(edit('b'))
    await vi.advanceTimersByTimeAsync(5_000)
    expect(texts(sent)).toEqual(['a'])
    finish(6)
    await vi.advanceTimersByTimeAsync(600)
    expect(sent.at(-1)).toMatchObject({ choices: { headline: 'b' }, revision: 6 })
  })

  it('tries again while the backend does not answer', async () => {
    const { autosave, sent, states } = start((draft, count) => {
      if (count < 3) throw new ApiError(0, 'offline', 'Nobody there')
      return draft.revision + 1
    })
    autosave.change(edit('a'))
    await vi.advanceTimersByTimeAsync(700)
    expect(autosave.status).toBe('failed')
    await expect(autosave.flush()).rejects.toThrow('Nobody there')
    await vi.advanceTimersByTimeAsync(3_100)
    expect(texts(sent)).toEqual(['a', 'a', 'a'])
    expect(states.at(-1)).toBe('saved')
  })

  it('does not repeat what the backend refused', async () => {
    const { autosave, sent } = start(() => {
      throw new ApiError(422, 'invalid', 'A clip must be at least one second long')
    })
    autosave.change(edit('a'))
    await vi.advanceTimersByTimeAsync(20_000)
    expect(sent).toHaveLength(1)
    autosave.change(edit('b'))
    await vi.advanceTimersByTimeAsync(700)
    expect(sent).toHaveLength(2)
  })

  it('stops when another tab has saved, until you decide', async () => {
    const { autosave, sent } = start((draft) => {
      if (draft.revision === 5) {
        throw new ApiError(409, 'edit_conflict', 'Another tab', null, { revision: 9 })
      }
      return draft.revision + 1
    })
    autosave.change(edit('mine'))
    await vi.advanceTimersByTimeAsync(700)
    expect(autosave.status).toBe('conflict')
    autosave.change(edit('still mine'))
    await vi.advanceTimersByTimeAsync(20_000)
    expect(sent).toHaveLength(1)
    await expect(autosave.flush()).rejects.toThrow('Decide first')
    autosave.overwrite(9)
    await vi.advanceTimersByTimeAsync(0)
    expect(sent.at(-1)).toMatchObject({ choices: { headline: 'still mine' }, revision: 9 })
    expect(autosave.status).toBe('saved')
  })

  it('sends old layouts only when undo brings them back', async () => {
    const { autosave, sent } = start()
    const [old, made] = [[] as PartSnapshot[], [] as PartSnapshot[]]
    const { choices } = edit('')
    // The backend made this layout itself.
    autosave.acceptParts(made)
    autosave.change({ choices, parts: made })
    await vi.advanceTimersByTimeAsync(700)
    expect(sent).toHaveLength(1)
    expect(sent[0]).not.toHaveProperty('parts')
    autosave.change({ choices, parts: old })
    await vi.advanceTimersByTimeAsync(0)
    expect(sent.at(-1)!.parts).toBe(old)
  })

  it('saves at the last moment when the page is closed', async () => {
    const { autosave, sent, first } = start()
    autosave.leave()
    expect(sent).toEqual([])
    autosave.change(edit('a'))
    autosave.leave()
    expect(texts(sent)).toEqual(['a'])
    // Undone before it was ever saved: nothing to do.
    const other = start()
    other.autosave.change(edit('b'))
    other.autosave.change(other.first)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(other.sent).toEqual([])
    expect(first.choices.headline).toBe('')
  })
})
