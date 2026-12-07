import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import StudioMedia from '../components/studio/StudioMedia.vue'
import { confirmDialog } from '../composables/useDialog'
import * as media from '../composables/mediaApi'
import * as chatMedia from '../composables/chatMediaApi'
import { showToastKey } from '../injection'
import { libraryEntry } from './models'

vi.mock('../composables/mediaApi', async importOriginal => ({
  ...(await importOriginal<typeof media>()),
  fetchMediaPage: vi.fn(),
  deleteMediaMany: vi.fn(),
  downloadMediaMany: vi.fn(),
}))
vi.mock('../composables/useDialog', () => ({ confirmDialog: vi.fn() }))
vi.mock('../composables/chatMediaApi', async importOriginal => ({
  ...(await importOriginal<typeof chatMedia>()),
  favouriteChatMedia: vi.fn(),
}))

const CHOICES = { models: ['venice/chroma'], chats: [{ id: 'c1', title: 'Fox chat' }] }
const ITEMS = ['a', 'b', 'c', 'd'].map(n => libraryEntry({ id: `lib:${n}.png`, name: `${n}.png` }))

async function mountMedia(counts = { image: 4, video: 0, audio: 0 }) {
  vi.mocked(media.fetchMediaPage).mockResolvedValue({
    items: ITEMS,
    total: ITEMS.length,
    choices: CHOICES,
    counts,
    fresh: true,
  })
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
    vi.mocked(media.fetchMediaPage).mockResolvedValue({
      items: ITEMS,
      total: ITEMS.length,
      choices: CHOICES,
      counts: { image: 4, video: 0, audio: 0 },
      fresh: true,
    })
    await flushPromises()
    await w.findAll('.check')[1]?.trigger('click')
    await w.find('.selbar button[aria-label="Delete"]').trigger('click')
    await flushPromises()
    expect(toast).toHaveBeenCalledWith(expect.stringContaining('1 file was kept'))
  })

  it('shows pictures, videos and sound on separate tabs, each asked of the server', async () => {
    localStorage.clear()
    const w = await mountMedia()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ kind: 'image' })
    expect(w.findAll('.tabs button').map(b => b.text())).toEqual(['Pictures 4', 'Videos 0', 'Sound 0'])
    await w.findAll('.tabs button')[1]?.trigger('click')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ kind: 'video' })
    await w.findAll('.tabs button')[2]?.trigger('click')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ kind: 'audio' })
    await w.findAll('.tabs button')[0]?.trigger('click')
    await flushPromises()
  })

  type Media = Awaited<ReturnType<typeof mountMedia>>
  // A filter row by its label; a pill in it by its words (or an icon's name); a searchable list picked by typing
  const row = (w: Media, label: string) => w.findAll('.frow').find(r => r.find('.flabel').text() === label)
  const pill = async (w: Media, label: string, text: string) =>
    row(w, label)
      ?.findAll('button')
      .find(b => b.text() === text || b.attributes('aria-label') === text)
      ?.trigger('click')
  async function choose(w: Media, label: string, text: string): Promise<void> {
    const input = row(w, label)?.find('input[role="combobox"]')
    await input?.trigger('focus')
    await input?.setValue(text)
    await input?.trigger('keydown', { key: 'Enter' })
  }

  it('filters from the Filter popover, asking the server again, and clears them together', async () => {
    const w = await mountMedia()
    await w.find('button[aria-label="Filter"]').trigger('click')
    await pill(w, 'From', 'Orphaned')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ origin: 'orphan', source: 'all' })
    expect(w.find('.gbadge').text()).toBe('1')
    await pill(w, 'From', 'Uploaded') // one row: what made it, or where it is kept
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ origin: 'all', source: 'upload' })
    await w.find('.gclear').trigger('click')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ origin: 'all', source: 'all' })
    expect(w.find('.gbadge').exists()).toBe(false)
  })

  it('narrows by provider, cost, shape, model, chat and date (and length on videos), all asked of the server', async () => {
    const w = await mountMedia()
    await w.find('button[aria-label="Filter"]').trigger('click')
    expect(row(w, 'Length')).toBeUndefined() // pictures have no length
    await pill(w, 'Provider', 'Venice')
    await pill(w, 'Cost', '< $0.05')
    await pill(w, 'Shape', 'Portrait')
    await choose(w, 'Model', 'chroma')
    await choose(w, 'Chat', 'fox')
    await pill(w, 'Date', 'Week')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({
      provider: 'venice',
      cost: 'low',
      shape: 'portrait',
      model: 'venice/chroma',
      conversation: 'c1',
      when: 'week',
    })
    expect(w.find('.gbadge').text()).toBe('6')
    await w.find('.gclear').trigger('click')
    await flushPromises()
  })

  it('sorts from its ⇅ menu: newest first until picked, then that order, again to reverse', async () => {
    localStorage.setItem('media.tab', JSON.stringify('video'))
    const w = await mountMedia({ image: 4, video: 3, audio: 0 })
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

  it('stars what a chat made from its tile, and shows favourites only from the toolbar', async () => {
    const starrable = libraryEntry({ id: 'chat:c1:x.png', name: 'x.png', message_id: 7, media_id: 'm1' })
    vi.mocked(media.fetchMediaPage).mockResolvedValue({
      items: [starrable, ...ITEMS],
      total: 5,
      choices: CHOICES,
      counts: { image: 5, video: 0, audio: 0 },
      fresh: true,
    })
    const w = mount(StudioMedia)
    await flushPromises()
    // only the chat's picture can be starred; uploads have no star
    expect(w.findAll('.badge.fav')).toHaveLength(1)
    await w.find('.badge.fav').trigger('click')
    await flushPromises()
    expect(chatMedia.favouriteChatMedia).toHaveBeenCalledWith(7, 'm1', true)
    expect(w.find('.badge.fav').classes()).toContain('on')
    await w.find('button[aria-label="Favourites only"]').trigger('click')
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]).toMatchObject({ favourites: true })
  })
})
