import type { Crop, CropWindow, Part } from '@/api/framing'

/** Where the upper left corner of a window is. The same rule as in the backend. */
export function windowAt(window: CropWindow, time: number): { x: number; y: number } {
  const { points } = window
  const next = points.findIndex((point) => point.time_ms >= time)
  if (next === 0) return points[0]!
  if (next === -1) return points.at(-1)!
  const before = points[next - 1]!
  const after = points[next]!
  const part = (time - before.time_ms) / Math.max(1, after.time_ms - before.time_ms)
  return {
    x: before.x + part * (after.x - before.x),
    y: before.y + part * (after.y - before.y),
  }
}

/** The times of pictures are fractions, and the parts begin at whole milliseconds. */
const ROUNDING = 0.999

export function partAt<P extends Pick<Part, 'end_ms'>>(parts: P[], time: number): P | undefined {
  return parts.find((part) => time + ROUNDING < part.end_ms) ?? parts.at(-1)
}

export type FaceNow = {
  person: number
  box: [number, number, number, number]
  talking: number
}

/** Every face at one moment. Between two known places, it moves in a straight line. */
export function facesAt({ faces: tracks, shots }: Pick<Crop, 'faces' | 'shots'>, time: number) {
  const faces: FaceNow[] = []
  // Faces from before a camera cut must not stay in the first picture after it.
  const shot = shots.findLast(({ start_ms }) => start_ms <= time + ROUNDING)
  for (const track of tracks) {
    if (shot && track.start_ms + ROUNDING < shot.start_ms) continue
    const place = (time - track.start_ms) / track.step_ms
    const index = Math.floor(place)
    const before = track.boxes[index]
    if (index < 0 || !before) continue
    const after = track.boxes[index + 1] ?? before
    const part = place - index
    faces.push({
      person: track.person,
      box: before.map((value, i) => value + part * (after[i]! - value)) as FaceNow['box'],
      talking: track.talking[index] ?? 0,
    })
  }
  return faces
}
