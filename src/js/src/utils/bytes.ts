const UNITS = ['B', 'KB', 'MB', 'GB', 'TB']
const STEP = 1024

/** "512 B", "1.5 MB", "12 GB": one decimal under 10, none above. */
export function bytes(n: number): string {
  let value = n
  let unit = 0
  while (value >= STEP && unit < UNITS.length - 1) {
    value /= STEP
    unit++
  }
  return `${unit && value < 10 ? value.toFixed(1) : String(Math.round(value))} ${UNITS[unit] ?? ''}`
}
