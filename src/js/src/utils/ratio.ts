const COMMON = [
  [1, 1],
  [5, 4],
  [4, 3],
  [3, 2],
  [5, 3],
  [16, 9],
  [2, 1],
  [21, 9],
] as const
// Models round sizes to multiples of 8, 16 or 64, so 1344 × 768 is their 16:9
const TOLERANCE = 0.03

/** A picture's shape as people name it: "16:9", "3:4", or "3.2:1" when it's near no usual one. '' without a size. */
export function ratioLabel(width: number, height: number): string {
  if (!width || !height) return ''
  const long = Math.max(width, height) / Math.min(width, height)
  const off = ([w, h]: readonly [number, number]): number => Math.abs(long / (w / h) - 1)
  const nearest = COMMON.reduce<readonly [number, number]>((best, r) => (off(r) < off(best) ? r : best), COMMON[0])
  const [a, b] = off(nearest) <= TOLERANCE ? nearest : [Number(long.toFixed(2)), 1]
  return width >= height ? `${String(a)}:${String(b)}` : `${String(b)}:${String(a)}`
}
