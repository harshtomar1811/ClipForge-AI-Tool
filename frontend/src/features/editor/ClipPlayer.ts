import { pieceAt, type Piece } from '@/features/editor/time'

type Listener = {
  /** A picture is on the screen, or could be drawn now. */
  onPicture: (video: HTMLVideoElement, time: number) => void
  onPlaying: (isPlaying: boolean) => void
}

/** Half a picture. Waiting for the exact end would show the first picture of a cut. */
const EARLY_MS = 15
/** Longer than one picture lasts in the preview, which has at least 24 of them a second. */
const PICTURE_MS = 45
/** The second player is ready if it stands this close to the next piece. */
const CLOSE_MS = 60

/**
 * Plays a clip with its cuts, from a video that still contains everything.
 *
 * Jumping inside of a video takes a moment, and at every cut the sound would stop. So there
 * are two players for the same file. While one plays, the other one already waits at the
 * next piece. At the cut they change places, and nobody hears a gap.
 */
export class ClipPlayer {
  isPlaying = false
  private pieces: Piece[] = []
  private active = 0
  /** The piece that is playing. */
  private current = 0
  private frame = 0
  private readonly handles = [0, 0]
  /** The time of the picture that each player showed last. */
  private readonly pictures = [Number.NaN, Number.NaN]
  private readonly cleanUps: (() => void)[] = []
  private readonly videos: readonly [HTMLVideoElement, HTMLVideoElement]
  private readonly listener: Listener
  private isChanging = false

  constructor(videos: readonly [HTMLVideoElement, HTMLVideoElement], listener: Listener) {
    this.videos = videos
    this.listener = listener
    videos.forEach((video, index) => {
      const show = () => {
        if (index === this.active) this.show(this.time)
      }
      const stopped = () => {
        // Headphones were unplugged, or another program needs the sound.
        if (index === this.active && this.isPlaying && !this.isChanging) this.pause()
      }
      const names = ['seeked', 'loadeddata'] as const
      for (const name of names) video.addEventListener(name, show)
      video.addEventListener('pause', stopped)
      this.cleanUps.push(() => {
        for (const name of names) video.removeEventListener(name, show)
        video.removeEventListener('pause', stopped)
      })
      this.watch(video, index)
    })
  }

  get video() {
    return this.videos[this.active]!
  }

  /**
   * When the visible picture begins, in the original video. After a jump, `currentTime` is
   * the wanted moment, and the picture on the screen began up to a picture earlier.
   */
  get time() {
    const wanted = this.video.currentTime * 1000
    const shown = this.pictures[this.active]!
    return wanted - shown >= -1 && wanted - shown < PICTURE_MS ? shown : wanted
  }

  setPieces(pieces: Piece[]) {
    this.pieces = pieces
    this.current = pieceAt(pieces, this.time)
    if (this.isPlaying) this.leaveCut()
  }

  seek(time: number) {
    this.current = pieceAt(this.pieces, time)
    this.video.currentTime = time / 1000
    if (this.isPlaying) this.leaveCut()
  }

  /** While playing, nobody wants to be inside of a cut. */
  private leaveCut() {
    const piece = this.pieces[this.current]
    if (piece && this.time < piece.start_ms - EARLY_MS) {
      this.video.currentTime = piece.start_ms / 1000
    }
    this.prepareNext()
  }

  async play() {
    if (this.isPlaying || this.pieces.length === 0) return
    const last = this.pieces.at(-1)!
    const first = this.pieces[0]!
    let time = this.time
    if (time < first.start_ms - 1 || time >= last.end_ms - 60) time = first.start_ms
    this.current = pieceAt(this.pieces, time)
    const piece = this.pieces[this.current]!
    if (time < piece.start_ms) time = piece.start_ms
    if (Math.abs(time - this.time) > 1) this.video.currentTime = time / 1000
    this.setPlaying(true)
    this.prepareNext()
    try {
      await this.video.play()
    } catch {
      this.setPlaying(false)
      return
    }
    cancelAnimationFrame(this.frame)
    this.frame = requestAnimationFrame(this.follow)
  }

  pause() {
    cancelAnimationFrame(this.frame)
    for (const video of this.videos) video.pause()
    this.setPlaying(false)
  }

  /** Draw the same picture again, because something else has changed. */
  redraw() {
    this.show(this.time)
  }

  setMuted(isMuted: boolean) {
    for (const video of this.videos) video.muted = isMuted
  }

  destroy() {
    this.pause()
    this.videos.forEach((video, index) => {
      if (hasPictures(video)) video.cancelVideoFrameCallback(this.handles[index]!)
    })
    for (const cleanUp of this.cleanUps) cleanUp()
  }

  private readonly follow = () => {
    if (!this.isPlaying) return
    const piece = this.pieces[this.current]
    const { video } = this
    if (piece && (video.currentTime * 1000 >= piece.end_ms - EARLY_MS || video.ended)) {
      const next = this.pieces[this.current + 1]
      if (!next) {
        this.pause()
        return
      }
      this.current += 1
      this.jumpTo(next)
    } else if (!hasPictures(video)) {
      this.show(this.time)
    }
    this.frame = requestAnimationFrame(this.follow)
  }

  private jumpTo(piece: Piece) {
    // Pieces can touch each other, for example after a cut of only two pictures.
    if (Math.abs(this.time - piece.start_ms) < EARLY_MS) {
      this.prepareNext()
      return
    }
    const waiting = this.videos[1 - this.active]!
    const isReady =
      !waiting.seeking &&
      waiting.readyState >= 3 &&
      Math.abs(waiting.currentTime * 1000 - piece.start_ms) < CLOSE_MS
    if (!isReady) {
      this.video.currentTime = piece.start_ms / 1000
      this.prepareNext()
      return
    }
    this.isChanging = true
    const old = this.video
    this.active = 1 - this.active
    void waiting.play().catch(() => this.pause())
    old.pause()
    this.isChanging = false
    this.show(this.time)
    this.prepareNext()
  }

  private prepareNext() {
    const next = this.pieces[this.current + 1]
    const waiting = this.videos[1 - this.active]!
    if (!next || Math.abs(waiting.currentTime * 1000 - next.start_ms) < 1) return
    waiting.currentTime = next.start_ms / 1000
  }

  private watch(video: HTMLVideoElement, index: number) {
    if (!hasPictures(video)) return
    // The browser says exactly which picture is on the screen. `currentTime` can already
    // be one picture ahead, and at a cut that would be visible.
    this.handles[index] = video.requestVideoFrameCallback((_, picture) => {
      this.pictures[index] = picture.mediaTime * 1000
      if (index === this.active) this.show(this.pictures[index]!)
      this.watch(video, index)
    })
  }

  private show(time: number) {
    const piece = this.pieces[this.current]
    // The player always runs a little over the end of a piece. Keep the last good picture.
    if (this.isPlaying && piece && time >= piece.end_ms - 1) return
    this.listener.onPicture(this.video, time)
  }

  private setPlaying(isPlaying: boolean) {
    if (this.isPlaying === isPlaying) return
    this.isPlaying = isPlaying
    this.listener.onPlaying(isPlaying)
  }
}

function hasPictures(video: HTMLVideoElement) {
  return 'requestVideoFrameCallback' in video
}
