import { describe, expect, it } from 'vitest'
import { ago } from '../utils/ago'

describe('ago', () => {
  const now = Date.parse('2026-12-01T12:00:00Z')
  it('says how long ago, shortly', () => {
    expect(ago('2026-12-01T11:59:30Z', now)).toBe('just now')
    expect(ago('2026-12-01T11:55:00Z', now)).toBe('5 min ago')
    expect(ago('2026-12-01T09:00:00Z', now)).toBe('3 h ago')
    expect(ago('2026-11-29T12:00:00Z', now)).toBe('2 d ago')
  })
  it('gives the date after a week, and nothing for no time', () => {
    expect(ago('2026-11-12T12:00:00Z', now)).toMatch(/12/)
    expect(ago(null, now)).toBe('')
  })
})
