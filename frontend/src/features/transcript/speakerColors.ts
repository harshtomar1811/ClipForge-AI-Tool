// One colour per speaker, from the design tokens. Names always stand beside the
// colour, so nobody has to tell the colours apart.
const COLORS = [
  'text-primary-text',
  'text-progress',
  'text-warning',
  'text-success',
  'text-info',
  'text-destructive',
]

export const speakerColor = (position: number) => COLORS[position % COLORS.length]!
