import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import StudioMedia from '../components/studio/StudioMedia.vue'
import { confirmDialog } from '../composables/useDialog'
import * as media from '../composables/useMedia'
import { showToastKey } from '../injection'
import { libraryEntry } from './models'

vi.mock('../composables/useMedia', async importOriginal => ({
  ...(await importOriginal<typeof media>()),
  fetchMediaPage: vi.fn(),
  deleteMediaMany: vi.fn(),
  downloadMediaMany: vi.fn(),
}))
vi.mock('../composables/useDialog', () => ({ confirmDialog: vi.fn() }))

const CHOICES = { models: ['venice/chroma'], chats: [{ id: 'c1', title: 'Fox chat' }] }
const ITEMS = ['a', 'b', 'c', 'd'].map(n => libraryEntry({ id: `lib:${n}.png`, name: `${n}.png` }))

async function mountMedia() {
  vi.mocked(media.fetchMediaPage).mockResolvedValue({ items: ITEMS, total: ITEMS.length, choices: CHOICES })
  const w = mount(StudioMedia)
  await flushPromises()
  return w
}

describe('StudioMedia selecting', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('offers Select all from the start, and shows the bar with the count', async () => {
    const w = await mountMedia()
    expect(w.find('.selbar').exists()).toBe(false)
    await w.find('button[aria-label="Select all"]').trigger('click')
    expect(w.find('.selbar').text()).toContain('4 selected')
  })

  it('shift-click selects the range from the last tick', async () => {
    const w = await mountMedia()
    await w.findAll('.check')[0]?.trigger('click')
    await w.findAll('.check')[2]?.trigger('click', { shiftKey: true })
    expect(w.find('.selbar').text()).toContain('3 selected')
  })

  it('deletes the picked items after asking, then reloads', async () => {
    vi.mocked(confirmDialog).mockResolvedValue({ checked: false })
    vi.mocked(media.deleteMediaMany).mockResolvedValue({ deleted: ['lib:b.png', 'lib:d.png'], failed: [], kept: 0 })
    const w = await mountMedia()
    await w.findAll('.check')[1]?.trigger('click')
    await w.findAll('.check')[3]?.trigger('click')
    await w.find('.selbar button[aria-label="Delete"]').trigger('click')
    await flushPromises()
    expect(media.deleteMediaMany).toHaveBeenCalledWith(['lib:b.png', 'lib:d.png'])
    expect(w.find('.selbar').exists()).toBe(false)
  })

  it("says so when a deleted picture's file stayed because another card uses it as a reference", async () => {
    vi.mocked(confirmDialog).mockResolvedValue({ checked: false })
    vi.mocked(media.deleteMediaMany).mockResolvedValue({ deleted: ['lib:b.png'], failed: [], kept: 1 })
    const toast = vi.fn()
    const w = mount(StudioMedia, { global: { provide: { [showToastKey as symbol]: toast } } })
    vi.mocked(media.fetchMediaPage).mockResolvedValue({ items: ITEMS, total: ITEMS.length, choices: CHOICES })
    await flushPromises()
    await w.findAll('.check')[1]?.trigger('click')
    await w.find('.selbar button[aria-label="Delete"]').trigger('click')
    await flushPromises()
    expect(toast).toHaveBeenCalledWith(expect.stringContaining('1 file was kept'))
  })

  it('filters from the Filter popover, asking the server again, and clears them together', async () => {
    const w = await mountMedia()
    await w.find('button[aria-label="Filter"]').trigger('click')
    await w
      .findAll('.seg button')
      .find(b => b.text() === 'Videos')
      ?.trigger('click')
    await w.findAll('select')[1]?.setValue('orphan')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ kind: 'video', origin: 'orphan' })
    expect(w.find('.gbadge').text()).toBe('2')
    await w.find('.gclear').trigger('click')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ kind: 'all', origin: 'all' })
    expect(w.find('.gbadge').exists()).toBe(false)
  })

  it('narrows by length, model, chat and date, all asked of the server', async () => {
    const w = await mountMedia()
    await w.find('button[aria-label="Filter"]').trigger('click')
    const row = (label: string) =>
      w
        .findAll('.frow')
        .find(r => r.text().startsWith(label))
        ?.find('select')
    await row('Length')?.setValue('short')
    await row('Model')?.setValue('venice/chroma')
    await row('Chat')?.setValue('c1')
    await row('Date')?.setValue('week')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({
      length: 'short',
      model: 'venice/chroma',
      conversation: 'c1',
      when: 'week',
    })
    expect(w.find('.gbadge').text()).toBe('4')
  })

  it('sorts from its ⇅ menu: newest first until picked, then that order, again to reverse', async () => {
    const w = await mountMedia()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).not.toHaveProperty('sort')
    await w.find('.sort-btn').trigger('click')
    const length = () => w.findAll('.sort-row').find(r => r.text().startsWith('Length'))
    await length()?.trigger('click')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ sort: 'length', desc: true })
    await length()?.trigger('click')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ sort: 'length', desc: false })
    expect(w.find('.sort-btn').attributes('data-tip')).toBe('Sorted by length, shortest first')
  })
})
