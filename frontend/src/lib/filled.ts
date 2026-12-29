import type { CSSProperties } from 'react'

/** Tells a slider how far its coloured part reaches. See `styles/index.css`. */
export function filled(value: number, min: number, max: number): CSSProperties {
  const part = max > min ? (value - min) / (max - min) : 0
  return {
    '--filled': `${Math.round(Math.min(1, Math.max(0, part)) * 1000) / 10}%`,
  } as CSSProperties
}
