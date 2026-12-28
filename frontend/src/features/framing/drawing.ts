import type { Crop, Part } from '@/api/framing'
import { facesAt, windowAt } from '@/features/framing/geometry'

/** One colour for each person, on the picture and in the list. From light to be readable. */
export const PEOPLE_COLOURS = ['#a78bfa', '#38bdf8', '#4ade80', '#fb923c', '#f472b6', '#facc15']

export const colourOf = (person: number) => PEOPLE_COLOURS[person % PEOPLE_COLOURS.length]!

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
    painter.fillStyle = 'rgb(4 6 14 / 0.55)'
    painter.fillRect(0, 0, width, height)
    for (const window of windows) painter.clearRect(...window)
  }
  painter.lineWidth = 2 * pixelRatio
  painter.strokeStyle = '#ffffff'
  for (const [x, y, w, h] of windows) {
    painter.strokeRect(x + pixelRatio, y + pixelRatio, w - 2 * pixelRatio, h - 2 * pixelRatio)
  }
  painter.font = `600 ${12 * pixelRatio}px "Inter Variable", system-ui, sans-serif`
  painter.textBaseline = 'middle'
  for (const { person, box, talking } of facesAt(crop, time)) {
    const colour = colourOf(person)
    const [x, y, w, h] = [box[0] * width, box[1] * height, box[2] * width, box[3] * height]
    painter.lineWidth = (talking > 0.5 ? 3 : 1.5) * pixelRatio
    painter.strokeStyle = colour
    painter.strokeRect(x, y, w, h)
    const name = crop.people[person]?.name ?? ''
    const space = 6 * pixelRatio
    const line = 20 * pixelRatio
    const label = painter.measureText(name).width + 2 * space
    const top = y > line ? y - line : y + h
    painter.fillStyle = 'rgb(4 6 14 / 0.8)'
    painter.fillRect(x, top, label, line)
    painter.fillStyle = colour
    painter.fillText(name, x + space, top + line / 2)
  }
}

/** The vertical picture, as it will look. FFmpeg draws the real one later, in Task 6. */
export function drawVertical(
  painter: Painter,
  { width, height }: { width: number; height: number },
  video: HTMLVideoElement,
  part: Part | undefined,
  time: number,
) {
  const { videoWidth, videoHeight } = video
  if (!part || videoWidth === 0) return
  if (part.windows.length === 0) {
    drawFitted(painter, { width, height }, video)
    return
  }
  const share = height / part.windows.length
  part.windows.forEach((window, index) => {
    const { x, y } = windowAt(window, time)
    painter.drawImage(
      video,
      x * videoWidth,
      y * videoHeight,
      window.width * videoWidth,
      window.height * videoHeight,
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
  // The background: the middle of the picture, large, blurred and darker.
  const visible = Math.min(videoWidth, (videoHeight * width) / height)
  painter.save()
  painter.filter = `blur(${Math.round(width / 18)}px) brightness(0.55)`
  const edge = width / 8 // The blur would make the edges transparent.
  painter.drawImage(
    video,
    (videoWidth - visible) / 2,
    0,
    visible,
    videoHeight,
    -edge,
    -edge,
    width + 2 * edge,
    height + 2 * edge,
  )
  painter.restore()
  const scale = Math.min(width / videoWidth, height / videoHeight)
  const [w, h] = [videoWidth * scale, videoHeight * scale]
  painter.drawImage(video, (width - w) / 2, (height - h) / 2, w, h)
}
