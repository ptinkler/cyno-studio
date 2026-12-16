import { describe, expect, it } from 'vitest'
import { pricedBy } from '../composables/useStudioPrompt'

describe('pricedBy', () => {
  it('turns a Pollo estimate into USD with its discount in the tip', () => {
    expect(pricedBy({ estimate: { credits: 8, full_credits: 10 }, usd: null })).toEqual({
      usd: 0.48,
      tip: "Pollo's estimate: 8 credits (10 before discount)",
    })
  })

  it("shows Venice's USD price as it is", () => {
    expect(pricedBy({ estimate: null, usd: 0.98 })).toEqual({ usd: 0.98, tip: "Venice's price" })
  })

  it('shows nothing when the provider could not price it', () => {
    expect(pricedBy({ estimate: null, usd: null })).toBeNull()
  })
})
