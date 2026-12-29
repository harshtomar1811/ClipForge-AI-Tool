/** 3725000 becomes "1:02:05". */
export function formatDuration(milliseconds: number) {
  const total = Math.round(milliseconds / 1000)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = String(total % 60).padStart(2, '0')
  if (hours === 0) return `${minutes}:${seconds}`
  return `${hours}:${String(minutes).padStart(2, '0')}:${seconds}`
}

/** With tenths, for cutting: 83456 becomes "1:23.5". */
export function formatMoment(milliseconds: number) {
  const tenths = Math.round(Math.max(0, milliseconds) / 100)
  const seconds = String(Math.floor(tenths / 10) % 60).padStart(2, '0')
  return `${Math.floor(tenths / 600)}:${seconds}.${tenths % 10}`
}

/** For totals, where seconds do not matter: "12 h 5 min". */
export function formatHours(milliseconds: number) {
  const minutes = Math.round(milliseconds / 60_000)
  if (minutes === 0 && milliseconds > 0) return `${Math.round(milliseconds / 1000)} s`
  if (minutes < 60) return `${minutes} min`
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

/** Counts in steps of 1024, as Windows does. */
export function formatBytes(bytes: number) {
  const units = ['bytes', 'KB', 'MB', 'GB', 'TB']
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  const digits = unit < 2 || value >= 100 ? 0 : 1
  // Number() drops a trailing zero: "10 GB", not "10.0 GB".
  return `${Number(value.toFixed(digits))} ${units[unit]}`
}

export function formatDate(iso: string) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

const STEPS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['day', 86_400],
  ['hour', 3_600],
  ['minute', 60],
]

/** "2 hours ago". Older than a week, the date says more. */
export function formatAgo(iso: string, now = Date.now()) {
  const seconds = (now - new Date(iso).getTime()) / 1000
  if (seconds >= 7 * 86_400) {
    return new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' })
  }
  const step = STEPS.find(([, length]) => seconds >= length)
  if (!step) return 'just now'
  // English, because the whole page is.
  return new Intl.RelativeTimeFormat('en').format(-Math.floor(seconds / step[1]), step[0])
}
