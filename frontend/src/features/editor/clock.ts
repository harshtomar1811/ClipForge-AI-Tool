import { useSyncExternalStore } from 'react'

/**
 * The moment that the preview shows, in milliseconds of the original video.
 *
 * It changes with every picture. If it were normal React state, the whole editor would be
 * drawn again 30 times a second. So it lives outside, and each part of the page only
 * listens to what it needs, for example "which word is spoken now".
 */
export type Clock = {
  get: () => number
  set: (time: number) => void
  subscribe: (listener: () => void) => () => void
}

export function createClock(start: number): Clock {
  let time = start
  const listeners = new Set<() => void>()
  return {
    get: () => time,
    set: (next) => {
      if (next === time) return
      time = next
      for (const listener of listeners) listener()
    },
    subscribe: (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
  }
}

/** Draws the component again only when the selected value changes. It must be a plain one. */
export function useClock<Value extends string | number | boolean | null>(
  clock: Clock,
  select: (time: number) => Value,
): Value {
  return useSyncExternalStore(clock.subscribe, () => select(clock.get()))
}
