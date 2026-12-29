import type { Cut } from '@/api/exports'

export function describeCut(cut: Cut) {
  const seconds = `${((cut.end_ms - cut.start_ms) / 1000).toFixed(1)} s`
  switch (cut.kind) {
    case 'silence':
      return `Pause, ${seconds}`
    case 'unclear':
      return `Speech without words, ${seconds}`
    case 'own':
      return cut.text ? `Your cut “${shorten(cut.text)}”, ${seconds}` : `Your cut, ${seconds}`
    default:
      return `“${cut.text}”, ${seconds}`
  }
}

const shorten = (text: string) => (text.length > 60 ? `${text.slice(0, 57)}…` : text)

export function explainCut(cut: Cut) {
  if (cut.is_rough) return 'It runs into the next word, so you may hear the cut.'
  if (cut.kind === 'word') return 'Often a habit, but it can be part of the message.'
  if (cut.kind === 'unclear') return 'Perhaps an “um” that the transcript left out. Listen first.'
  return undefined
}
