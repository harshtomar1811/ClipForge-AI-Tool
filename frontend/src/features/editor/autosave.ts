import { ApiError } from '@/api/client'
import type { DraftSaved, PartSnapshot } from '@/api/editor'
import type { Edit } from '@/features/editor/history'

export type SaveStatus = 'saved' | 'waiting' | 'saving' | 'failed' | 'conflict'

type Send = (
  draft: Pick<Edit, 'choices'> & { revision: number; parts?: PartSnapshot[] },
) => Promise<DraftSaved>

type Listener = (status: SaveStatus, saved: Edit, answer?: DraftSaved) => void

/** Wait until you stop for a moment, but never longer than this. */
export const QUIET_MS = 500
export const LONGEST_MS = 1_400
const RETRY_MS = 3_000

/**
 * Saves an edit by itself.
 *
 * Only one request runs at a time, and the newest state always wins. If the backend does
 * not answer, it tries again until it does. If another tab has saved in the meantime,
 * it stops and asks: overwriting without a question would lose somebody's work.
 */
export class Autosave {
  status: SaveStatus = 'saved'
  /** Why the last try did not work. */
  error: Error | null = null
  private saved: Edit
  private wanted: Edit
  private timer: ReturnType<typeof setTimeout> | undefined
  private unsavedSince: number | null = null
  private running: Promise<void> | null = null
  private revision: number
  private readonly send: Send
  private readonly listener: Listener

  constructor(send: Send, edit: Edit, revision: number, listener: Listener) {
    this.send = send
    this.saved = edit
    this.wanted = edit
    this.revision = revision
    this.listener = listener
  }

  change(edit: Edit) {
    this.wanted = edit
    if (this.status === 'conflict') return
    if (!this.isBehind) {
      clearTimeout(this.timer)
      this.unsavedSince = null
      if (!this.running) this.report('saved')
      return
    }
    if (this.running) return // It looks for newer changes when it is done.
    // The page can only show old layouts again when the backend has them.
    if (edit.parts !== this.saved.parts) void this.run()
    else this.schedule()
  }

  /** The server made these layouts itself, so they need no saving. */
  acceptParts(parts: PartSnapshot[] | null) {
    this.saved = { ...this.saved, parts }
    this.wanted = { ...this.wanted, parts }
  }

  /** Save now, for example before an export. Fails if that is not possible. */
  async flush() {
    clearTimeout(this.timer)
    while (this.running || this.isBehind) {
      if (this.status === 'conflict') throw new Error('Decide first which changes to keep.')
      await (this.running ?? this.run())
      if (this.status === 'failed') throw this.error ?? new Error('Saving did not work.')
    }
  }

  /** The page is being closed. There is no time to wait for an answer. */
  leave() {
    clearTimeout(this.timer)
    if (this.isBehind && this.status !== 'conflict') void this.request().catch(() => {})
  }

  /** You decided: these changes replace the ones of the other tab. */
  overwrite(revision: number) {
    this.revision = revision
    this.report('waiting')
    void this.run()
  }

  private get isBehind() {
    return this.wanted.choices !== this.saved.choices || this.wanted.parts !== this.saved.parts
  }

  private schedule() {
    this.unsavedSince ??= Date.now()
    const left = this.unsavedSince + LONGEST_MS - Date.now()
    clearTimeout(this.timer)
    this.timer = setTimeout(() => void this.run(), Math.max(0, Math.min(QUIET_MS, left)))
    this.report('waiting')
  }

  private request() {
    const { choices, parts } = this.wanted
    const isRestored = parts !== null && parts !== this.saved.parts
    return this.send({ choices, revision: this.revision, ...(isRestored ? { parts } : {}) })
  }

  private run(): Promise<void> {
    this.running ??= this.save().finally(() => {
      this.running = null
      if (this.status === 'saved' && this.isBehind) this.schedule()
    })
    return this.running
  }

  private async save() {
    const edit = this.wanted
    if (this.status !== 'failed') this.report('saving')
    try {
      const answer = await this.request()
      this.revision = answer.revision
      this.saved = edit
      this.unsavedSince = null
      this.report('saved', answer)
    } catch (error) {
      this.error = error instanceof Error ? error : new Error('Saving did not work.')
      const code = error instanceof ApiError ? error.code : 'offline'
      if (code === 'edit_conflict') {
        this.report('conflict')
      } else if (code === 'conflict' && edit.parts !== this.saved.parts) {
        // The clip was framed again meanwhile. Its new layouts stay, the rest is saved.
        this.saved = { ...this.saved, parts: edit.parts }
        this.report('waiting')
        this.timer = setTimeout(() => void this.run(), 0)
      } else {
        this.report('failed')
        // A refused edit stays refused until you change it. Everything else may pass.
        const isRefused =
          error instanceof ApiError && !error.isOffline && error.status >= 400 && error.status < 500
        if (!isRefused) this.timer = setTimeout(() => void this.run(), RETRY_MS)
      }
    }
  }

  /** Stop for good, when the editor is closed. */
  stop() {
    clearTimeout(this.timer)
  }

  private report(status: SaveStatus, answer?: DraftSaved) {
    if (status === this.status && !answer) return
    this.status = status
    this.listener(status, this.saved, answer)
  }
}
