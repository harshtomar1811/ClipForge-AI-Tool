/**
 * A design token as a colour for a canvas. A canvas cannot read CSS variables by itself,
 * and raw colours belong only into `styles/index.css`.
 */
export function token(name: string) {
  const known = tokens.get(name)
  if (known) return known
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim()
  if (value) tokens.set(name, value)
  return value
}

const tokens = new Map<string, string>()
