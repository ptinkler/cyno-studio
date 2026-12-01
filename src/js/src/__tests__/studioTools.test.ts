/**
 * The Tools page's "Clear blocked generations" row: shown only while there are some, and it asks before clearing.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import StudioTools from '../components/studio/StudioTools.vue'
import * as media from '../composables/mediaApi'
import { confirmDialog } from '../composables/useDialog'
import { showToastKey } from '../injection'

vi.mock('../composables/mediaApi', async importOriginal => ({
  ...(await importOriginal<typeof media>()),
  fetchBlockedCounts: vi.fn(),
  clearBlocked: vi.fn(),
}))
vi.mock('../composables/useDialog', () => ({ confirmDialog: vi.fn() }))

const toast = vi.fn()
const make = () => mount(StudioTools, { global: { provide: { [showToastKey as symbol]: toast } } })
const row = (w: ReturnType<typeof make>) => w.findAll('button.link').find(b => b.text().includes('Clear blocked'))

beforeEach(() => {
  vi.mocked(media.fetchBlockedCounts).mockReset()
  vi.mocked(media.clearBlocked).mockReset()
  vi.mocked(confirmDialog).mockReset()
  toast.mockReset()
})

describe('Clear blocked generations', () => {
  it('is hidden when nothing is blocked', async () => {
    vi.mocked(media.fetchBlockedCounts).mockResolvedValue({ moderated: 0, black: 0 })
    const w = make()
    await flushPromises()
    expect(row(w)).toBeUndefined()
  })

  it('shows the counts, asks, clears and hides', async () => {
    vi.mocked(media.fetchBlockedCounts)
      .mockResolvedValueOnce({ moderated: 2, black: 1 })
      .mockResolvedValueOnce({ moderated: 0, black: 0 })
    vi.mocked(confirmDialog).mockResolvedValue({ checked: false })
    vi.mocked(media.clearBlocked).mockResolvedValue({ cleared: 3 })
    const w = make()
    await flushPromises()
    const button = row(w)
    expect(button?.text()).toContain('Clear blocked generations (3)')
    expect(button?.text()).toContain('2 blocked by a content filter · 1 all-black picture')
    await button?.trigger('click')
    await flushPromises()
    expect(media.clearBlocked).toHaveBeenCalledOnce()
    expect(toast).toHaveBeenCalledWith('Cleared 3 blocked generations', 'success')
    expect(row(w)).toBeUndefined()
  })

  it('keeps everything when the question is cancelled', async () => {
    vi.mocked(media.fetchBlockedCounts).mockResolvedValue({ moderated: 1, black: 0 })
    vi.mocked(confirmDialog).mockResolvedValue(false)
    const w = make()
    await flushPromises()
    await row(w)?.trigger('click')
    await flushPromises()
    expect(media.clearBlocked).not.toHaveBeenCalled()
  })
})
