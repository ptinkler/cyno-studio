import { describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'
import { estimateChatCost } from '../composables/chatToolsApi'
import type { Mode } from '../composables/composerPrefs'
import type { TurnSettingsBody } from '../composables/useComposerSettings'
import { pricedBy, useStudioEstimate } from '../composables/useStudioPrompt'

vi.mock('../composables/chatToolsApi', () => ({ estimateChatCost: vi.fn(), enhanceChatPrompt: vi.fn() }))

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

describe('useStudioEstimate', () => {
  it('asks OpenRouter for nothing and says why there is no quote', async () => {
    vi.useFakeTimers()
    const estimate = useStudioEstimate({
      mode: ref<Mode>('image'),
      selected: { image: 'google/gemini-nano-banana-3', video: '', audio: '' },
      turnSettings: () => ({}) as TurnSettingsBody, // no request is made, so no settings are read
      attachments: ref([]),
      draft: ref(''),
    })
    await vi.runAllTimersAsync()
    await nextTick()
    expect(estimateChatCost).not.toHaveBeenCalled()
    expect(estimate.value?.usd).toBeNull()
    expect(estimate.value?.tip).toContain("OpenRouter can't price a job before it runs")
    vi.useRealTimers()
  })
})
