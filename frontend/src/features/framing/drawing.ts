import type { Crop, CropWindow, Layout, Part } from '@/api/framing'
import { facesAt, windowAt } from '@/features/framing/geometry'
import { token } from '@/lib/tokens'

const PEOPLE = 6

const nameOf = (person: number) => `person-${(person % PEOPLE) + 1}`

/** One colour for each person, on the picture and in the list. */
export const colourOf = (person: number) => `var(--${nameOf(person)})`

type Painter = CanvasRenderingContext2D

/** The boxes around faces, and the windows. Everything outside of them is darker. */
export function drawOverlay(
  painter: Painter,
  { width, height }: { width: number; height: number },
  crop: Crop,
  part: Part | undefined,
  time: number,
  pixelRatio: number,
) {
  painter.clearRect(0, 0, width, height)
  if (!part) return
  const windows = part.windows.map((window) => {
    const { x, y } = windowAt(window, time)
    return [x * width, y * height, window.width * width, window.height * height] as const
  })
  if (windows.length > 0) {
    painter.fillStyle = token('shade')
    painter.fillRect(0, 0, width, height)
    for (const window of windows) painter.clearRect(...window)
  }
  painter.lineWidth = 2 * pixelRatio
  painter.strokeStyle = token('foreground')
  for (const [x, y, w, h] of windows) {
    painter.strokeRect(x + pixelRatio, y + pixelRatio, w - 2 * pixelRatio, h - 2 * pixelRatio)
  }
  painter.font = `600 ${12 * pixelRatio}px "Inter Variable", system-ui, sans-serif`
  painter.textBaseline = 'middle'
  for (const { person, box, talking } of facesAt(crop, time)) {
    const colour = token(nameOf(person))
    const [x, y, w, h] = [box[0] * width, box[1] * height, box[2] * width, box[3] * height]
    painter.lineWidth = (talking > 0.5 ? 3 : 1.5) * pixelRatio
    painter.strokeStyle = colour
    painter.strokeRect(x, y, w, h)
    const name = crop.people[person]?.name ?? ''
    const space = 6 * pixelRatio
    const line = 20 * pixelRatio
    const label = painter.measureText(name).width + 2 * space
    const top = y > line ? y - line : y + h
    painter.fillStyle = token('shade-strong')
    painter.fillRect(x, top, label, line)
    painter.fillStyle = colour
    painter.fillText(name, x + space, top + line / 2)
  }
}

/** The vertical picture, as FFmpeg makes it later. `zoom` comes closer to one point. */
export function drawVertical(
  painter: Painter,
  { width, height }: { width: number; height: number },
  video: HTMLVideoElement,
  part: { layout: Layout; windows?: CropWindow[] } | undefined,
  time: number,
  zoom = { factor: 1, x: 0.5, y: 0.5 },
) {
  const { videoWidth, videoHeight } = video
  if (!part || videoWidth === 0) return
  const { windows = [] } = part
  if (windows.length === 0) {
    drawFitted(painter, { width, height }, video)
    return
  }
  const share = height / windows.length
  const kept = 1 / zoom.factor
  windows.forEach((window, index) => {
    const { x, y } = windowAt(window, time)
    painter.drawImage(
      video,
      (x + window.width * (1 - kept) * zoom.x) * videoWidth,
      (y + window.height * (1 - kept) * zoom.y) * videoHeight,
      window.width * kept * videoWidth,
      window.height * kept * videoHeight,
      0,
      index * share,
      width,
      share,
    )
  })
}

function drawFitted(
  painter: Painter,
  { width, height }: { width: number; height: number },
  video: HTMLVideoElement,
) {
  const { videoWidth, videoHeight } = video
  // The background: the middle of the picture, large, blurred and darker, as in graph.py.
  const visible = Math.min(videoWidth, (videoHeight * width) / height)
  const left = (videoWidth - visible) / 2
  painter.save()
  // Blurring makes the edges transparent, so the same picture without it lies below.
  for (const blur of ['', `blur(${Math.round(width / 9)}px) `]) {
    painter.filter = `${blur}brightness(0.55)`
    painter.drawImage(video, left, 0, visible, videoHeight, 0, 0, width, height)
  }
  painter.restore()
  const scale = Math.min(width / videoWidth, height / videoHeight)
  const [w, h] = [videoWidth * scale, videoHeight * scale]
  painter.drawImage(video, (width - w) / 2, (height - h) / 2, w, h)
}
