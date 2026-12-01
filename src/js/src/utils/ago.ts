const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR
const WEEK = 7 * DAY

// How long ago a time was, short: "just now", "5 min", "3 h", "2 d", then the date ("12 Nov")
export function ago(iso: string | null | undefined, now: number = Date.now()): string {
  const at = Date.parse(iso ?? '')
  if (Number.isNaN(at)) return ''
  const gap = Math.max(0, now - at)
  if (gap < MINUTE) return 'just now'
  if (gap >= WEEK) return new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
  const [unit, size] = STEPS.find(([, , below]) => gap < below) ?? ['d', DAY, WEEK]
  return `${String(Math.floor(gap / size))} ${unit} ago`
}

// [what it says, how long one is, up to which gap it's used]
const STEPS: readonly (readonly [string, number, number])[] = [
  ['min', MINUTE, HOUR],
  ['h', HOUR, DAY],
  ['d', DAY, WEEK],
]
