import '@testing-library/jest-dom/vitest'

import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// Things that every browser has, and the pretended one of these tests does not.
class Observer {
  observe() {}
  unobserve() {}
  disconnect() {}
}
Object.assign(window, {
  ResizeObserver: Observer,
  scrollTo: () => {},
  // As wide as a normal screen.
  matchMedia: (query: string) => ({
    matches: /min-width: (\d+)px/.test(query),
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }),
})
Element.prototype.scrollIntoView = () => {}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
