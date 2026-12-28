import { describe, expect, it } from 'vitest'
import { veniceBreakdown, veniceTotal } from '../utils/veniceBalance'

describe('the Venice balance', () => {
  it('adds the plan credits to the dollars and says what is what', () => {
    const parts = { venice: 1.24, veniceCredits: 17.76, veniceDiem: 1.5 }
    expect(veniceTotal(parts)).toBeCloseTo(19)
    expect(veniceBreakdown(parts)).toBe('$17.76 plan credits + $1.24 USD · 1.5 DIEM')
  })

  it('says so when the plan credits could not be read, so a low figure is not taken for the whole', () => {
    expect(veniceBreakdown({ venice: 1.24, veniceCredits: null, veniceDiem: null })).toBe(
      '$1.24 USD, plan credits not read',
    )
    expect(veniceBreakdown({ venice: 1.24, veniceCredits: 0, veniceDiem: 0 })).toBe('$1.24 USD')
  })
})
