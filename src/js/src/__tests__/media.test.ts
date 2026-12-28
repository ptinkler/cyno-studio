import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'
import MediaPicker from '../components/media/MediaPicker.vue'
import { mediaOrigin } from '../utils/mediaOrigin'
import type { LibraryEntry } from '../composables/mediaApi'
import { all, one } from './dom'
import { fakeServer } from './fakeServer'
import { stubIntersectionObserver } from './intersection'
import { character, libraryEntry } from './models'

const ITEMS = [
  libraryEntry({ id: 'lib:a.png', name: 'a.png', url: '/a', created_at: '2026-10-07' }),
  libraryEntry({
    id: 'chat:c:g.png',
    source: 'generated',
    origin: 'chat',
    name: 'g.png',
    url: '/g',
    conversation_id: 'c',
    conversation_title: 'Fox chat',
    prompt: 'fox in snow',
  }),
]

describe('mediaOrigin', () => {
  it('names where an item is from', () => {
    expect(ITEMS.map(mediaOrigin)).toEqual(['Library', 'Fox chat'])
    expect(mediaOrigin({ origin: 'orphan', conversation_title: 'Old chat' })).toBe('Old chat (orphaned)')
    expect(mediaOrigin({ origin: 'orphan' })).toBe('Orphaned')
  })
})

// The picker pages and filters server-side, so the stub answers the way /api/media does: apply the query, then
// slice. Uploads join the library, as on the server; `again`: the upload is that stored picture, sent again.
function stubLibrary(rows = ITEMS, again?: string) {
  const library = [...rows]
  const asked: URLSearchParams[] = []
  fakeServer(({ url }) => {
    if (url.includes('/api/characters'))
      return { characters: [character({ id: 3, name: 'Linh', images: ['a.png', 'b.png'] })] }
    if (url.endsWith('/api/media/upload')) {
      const stored = library.find(i => i.id === again)
      if (stored) return stored
      const item = libraryEntry({ id: `lib:new${String(library.length)}.png`, name: 'new.png', url: '/n' })
      library.unshift(item)
      return item
    }
    const p = new URL(url, 'http://t').searchParams
    asked.push(p)
    const q = (p.get('q') ?? '').toLowerCase()
    const matches = (i: LibraryEntry): boolean =>
      (!p.get('kind') || i.kind === p.get('kind')) &&
      (!p.get('source') || i.source === p.get('source')) &&
      (!p.get('origin') || i.origin === p.get('origin')) &&
      (!p.get('conversation') || i.conversation_id === p.get('conversation')) &&
      (!q || [i.prompt, i.name, i.conversation_title].some(v => v?.toLowerCase().includes(q)))
    const hits = library.filter(matches)
    const offset = Number(p.get('offset') ?? 0)
    const limit = Number(p.get('limit') ?? 0)
    const items = limit ? hits.slice(offset, offset + limit) : hits.slice(offset)
    const counts = {
      image: library.filter(i => i.kind === 'image').length,
      video: library.filter(i => i.kind === 'video').length,
      audio: library.filter(i => i.kind === 'audio').length,
    }
    return { items, total: hits.length, offset, choices: { models: [], chats: [] }, counts, fresh: true }
  })
  return asked
}

const pickFile = (name = 'n.png'): void => {
  const input = one(HTMLInputElement, 'input[type=file]')
  Object.defineProperty(input, 'files', { value: [new File(['x'], name, { type: 'image/png' })], configurable: true })
  input.dispatchEvent(new Event('change'))
}

const pillIn = (label: string, text: string): HTMLElement => {
  const frow = all('.frow').find(r => r.querySelector('.flabel')?.textContent === label)
  const found = [...(frow?.querySelectorAll('button') ?? [])].find(b => b.textContent.trim() === text)
  if (!found) throw new Error(`No ${text} pill in ${label}`)
  return found
}

describe('MediaPicker', () => {
  beforeEach(() => {
    stubLibrary()
  })

  async function open(props: Record<string, unknown> = {}) {
    const w = mount(MediaPicker, { props: { open: false, ...props }, attachTo: document.body })
    await w.setProps({ open: true })
    await flushPromises()
    return w
  }

  it('offers only images and emits the picked ones', async () => {
    const withVideo = [...ITEMS, libraryEntry({ id: 'lib:v.mp4', kind: 'video', name: 'v.mp4', url: '/v' })]
    stubLibrary(withVideo)
    const w = await open({ source: 'all' })
    expect(document.querySelector('[role="tablist"]')).toBeNull() // pictures only: no tabs
    const tiles = all('.tile')
    expect(tiles).toHaveLength(2)
    expect(one('.actions .muted').textContent).toBe('Nothing picked yet')
    tiles[0]?.click()
    tiles[1]?.click()
    await flushPromises()
    expect(one('.actions .muted').textContent).toBe('2 pictures picked')
    one('.actions .btn-primary').click()
    expect(w.emitted('pick')?.[0]).toEqual([
      [expect.objectContaining({ id: 'lib:a.png' }), expect.objectContaining({ id: 'chat:c:g.png' })],
    ])
    expect(w.emitted('close')).toBeTruthy()
    w.unmount()
  })

  it('for a clip, offers only video and sound tabs, a sound tile, and one pick', async () => {
    const sound = libraryEntry({ id: 'lib:s.wav', kind: 'audio', name: 's.wav', url: '/s', prompt: 'Hello there' })
    stubLibrary([...ITEMS, sound])
    const w = await open({ kinds: ['video', 'audio'], multiple: false, source: 'all' })
    expect(all('[role="tab"]').map(t => t.textContent.trim().replace(/\s+\d+$/, ''))).toEqual(['Videos', 'Sound'])
    expect(one('.dropzone').textContent).toContain('Drag & drop videos or sound clips here')
    all('[role="tab"]')[1]?.click()
    await flushPromises()
    expect(one('.tile .sound-name').textContent).toBe('Hello there')
    all('.tile')[0]?.click()
    await flushPromises()
    one('.actions .btn-primary').click()
    expect(w.emitted('pick')?.[0]).toEqual([[expect.objectContaining({ id: 'lib:s.wav' })]])
    w.unmount()
  })

  it("shows pictures and videos as tabs and keeps to each kind's cap", async () => {
    const withVideo = [...ITEMS, libraryEntry({ id: 'lib:v.mp4', kind: 'video', name: 'v.mp4', url: '/v' })]
    stubLibrary(withVideo)
    const w = await open({ kinds: ['image', 'video'], limits: { image: 1, video: 1 }, source: 'all' })
    const tiles = all('.tile')
    expect(tiles).toHaveLength(2)
    tiles[0]?.click()
    tiles[1]?.click() // over the picture cap of 1: refused
    await flushPromises()
    expect(all('.tile.selected')).toHaveLength(1)
    all('[role="tab"]')[1]?.click()
    await flushPromises()
    expect(all('.tile')).toHaveLength(1)
    all('.tile')[0]?.click()
    await flushPromises()
    expect(one('.actions .muted').textContent).toBe('1 of 1 picture · 1 of 1 video')
    w.unmount()
  })

  it('rests on uploads: not counted as a filter, and Clear goes back to it', async () => {
    const w = await open()
    expect(all('.tile')).toHaveLength(1) // ITEMS: one upload, one generated
    expect(document.querySelector('.nbadge')).toBeNull()
    one('button[aria-label="Filter"]').click()
    await flushPromises()
    pillIn('From', 'Generated').click()
    await flushPromises()
    expect(one('.nbadge').textContent).toBe('1')
    one('.gclear').click()
    await flushPromises()
    expect(all('.tile')).toHaveLength(1)
    expect(document.querySelector('.nbadge')).toBeNull()
    w.unmount()
  })

  it('says there are no uploads yet, when there are none', async () => {
    stubLibrary(ITEMS.filter(i => i.source !== 'upload'))
    const w = await open()
    expect(one('.body .empty').textContent.trim()).toBe('No uploads yet: drop or paste pictures below.')
    w.unmount()
  })

  it('keeps the filters per chat, in this browser', async () => {
    const w = await open({ chat: 'c' })
    one('button[aria-label="Filter"]').click()
    await flushPromises()
    pillIn('From', 'Generated').click()
    await flushPromises()
    await w.setProps({ open: false })
    await w.setProps({ open: true })
    await flushPromises()
    expect(all('.tile')).toHaveLength(1)
    expect(one('.nbadge').textContent).toBe('1')
    await w.setProps({ open: false, chat: 'other' })
    await w.setProps({ open: true })
    await flushPromises()
    expect(document.querySelector('.nbadge')).toBeNull()
    w.unmount()
  })

  it("offers the characters' pictures from From, picked like any other", async () => {
    const w = await open({ characters: true, chat: 'c' })
    one('button[aria-label="Filter"]').click()
    await flushPromises()
    pillIn('From', 'Characters').click()
    await flushPromises()
    const tiles = all('.tile')
    expect(tiles).toHaveLength(2)
    tiles[0]?.click()
    await flushPromises()
    one('.actions .btn-primary').click()
    expect(w.emitted('pick')?.[0]).toEqual([[expect.objectContaining({ id: 'char:3/a.png', name: 'Linh 1' })]])
    w.unmount()
  })

  it('offers no Characters where they are not wanted', async () => {
    const w = await open()
    one('button[aria-label="Filter"]').click()
    await flushPromises()
    expect(() => pillIn('From', 'Characters')).toThrow()
    w.unmount()
  })

  it('offers the chat it was opened from first, as "This chat"', async () => {
    const w = await open({ chat: 'c' })
    one('button[aria-label="Filter"]').click()
    await flushPromises()
    one(HTMLInputElement, 'input[aria-label="Chat"]').dispatchEvent(new Event('focus'))
    await flushPromises()
    const options = all('[role="option"]').map(o => o.textContent.trim())
    expect(options.slice(0, 2)).toEqual(['This chat', 'Any'])
    w.unmount()
  })

  it('opens on every upload, from any chat', async () => {
    const asked = stubLibrary()
    const w = await open()
    expect(all('.tile')).toHaveLength(1)
    expect(asked.at(-1)?.get('source')).toBe('upload')
    expect(asked.at(-1)?.get('conversation') ?? '').toBe('')
    w.unmount()
  })

  it('single mode swaps the selection', async () => {
    const w = await open({ multiple: false, source: 'all' })
    const tiles = all('.tile')
    tiles[0]?.click()
    tiles[1]?.click()
    await flushPromises()
    expect(all('.tile.selected')).toHaveLength(1)
    w.unmount()
  })

  it('an upload shows as a tile, picked, as soon as it is stored', async () => {
    const asked = stubLibrary()
    const w = await open({ source: 'all' })
    const before = asked.length
    pickFile()
    await flushPromises()
    expect(all('.tile')).toHaveLength(3)
    expect(all('.tile.selected')).toHaveLength(1)
    expect(asked).toHaveLength(before) // no reload: the tile was put in straight away
    w.unmount()
  })

  it('an upload shows at the top, picked, and the filters stay as they were', async () => {
    const w = await open()
    one('button[aria-label="Filter"]').click()
    await flushPromises()
    pillIn('From', 'Generated').click()
    await flushPromises()
    expect(all('.tile')).toHaveLength(1)
    pickFile()
    await flushPromises()
    expect(all('.tile')).toHaveLength(2)
    expect(all('.tile')[0]?.classList.contains('selected')).toBe(true)
    expect(one('.nbadge').textContent).toBe('1') // Generated: set, and still set
    w.unmount()
  })

  it('a picture uploaded again moves to the top instead of showing twice', async () => {
    const asked = stubLibrary(ITEMS, 'chat:c:g.png')
    const w = await open({ source: 'all' })
    const before = asked.length
    pickFile()
    await flushPromises()
    expect(all('.tile')).toHaveLength(2)
    expect(all('.tile.selected')).toHaveLength(1)
    expect(all('.tile')[0]?.classList.contains('selected')).toBe(true)
    expect(asked).toHaveLength(before)
    w.unmount()
  })

  it('the eye shows a picture large, just to look: the tile stays unpicked', async () => {
    const w = await open()
    one('.tile .badge.view').click()
    await flushPromises()
    expect(document.querySelector('.gm-back.raised .gm-card')).not.toBeNull()
    expect(all('.tile.selected')).toHaveLength(0)
    expect(document.querySelector('.gm-grid')).toBeNull() // no Edit / Animate / Character from here
    one('.gm-x').click()
    await flushPromises()
    expect(document.querySelector('.gm-card')).toBeNull()
    w.unmount()
  })

  it('a filter change empties the grid at once, before the answer comes', async () => {
    const w = await open({ source: 'all' })
    expect(all('.tile')).toHaveLength(2)
    one('button[aria-label="Filter"]').click()
    await flushPromises()
    pillIn('From', 'Uploaded').click()
    await nextTick()
    expect(all('.tile')).toHaveLength(0)
    expect(one('.body .empty').textContent).toBe('Loading…')
    await flushPromises()
    expect(all('.tile')).toHaveLength(1)
    w.unmount()
  })
})

describe('MediaGrid lazy rendering', () => {
  it('renders a batch of thumbnail tiles, then more as the end scrolls into view', async () => {
    const { default: MediaGrid } = await import('../components/media/MediaGrid.vue')
    const observer = stubIntersectionObserver()
    const items = Array.from({ length: 130 }, (_, n) =>
      libraryEntry({ id: `lib:${String(n)}.png`, url: `/full/${String(n)}`, thumb_url: `/thumb/${String(n)}` }),
    )
    const w = mount(MediaGrid, { props: { items, pageSize: 50 } })
    await flushPromises()
    expect(w.findAll('.tile')).toHaveLength(50)
    // Tiles use the small thumbnail and load lazily — never the full file
    const img = w.find('.tile img')
    expect(img.attributes('src')).toBe('/thumb/0')
    expect(img.attributes('loading')).toBe('lazy')
    observer.reveal()
    await flushPromises()
    expect(w.findAll('.tile')).toHaveLength(100)
    observer.reveal()
    await flushPromises()
    expect(w.findAll('.tile')).toHaveLength(130)
    expect(w.find('.sentinel').exists()).toBe(false)
    // New filter results start from the first page again
    await w.setProps({ items: items.slice(0, 80) })
    expect(w.findAll('.tile')).toHaveLength(50)
    observer.restore()
    w.unmount()
  })

  it('asks the caller for more once every loaded tile is shown (server paging)', async () => {
    const { default: MediaGrid } = await import('../components/media/MediaGrid.vue')
    const observer = stubIntersectionObserver()
    // A full server page already loaded, with more rows waiting on the server
    const pages = Array.from({ length: 80 }, (_, i) => libraryEntry({ id: `lib:${String(i)}.png` }))
    const w = mount(MediaGrid, { props: { items: pages.slice(0, 50), pageSize: 50, hasMore: true } })
    await flushPromises()
    expect(w.findAll('.tile')).toHaveLength(50)
    observer.reveal() // reaching the end of the loaded page asks for the next
    await flushPromises()
    expect(w.emitted('more')).toHaveLength(1)
    // The parent appends the next page to the end — the window isn't reset to the top
    await w.setProps({ items: pages, hasMore: false })
    observer.reveal()
    await flushPromises()
    expect(w.findAll('.tile')).toHaveLength(80)
    expect(w.find('.sentinel').exists()).toBe(false) // nothing more to load
    observer.restore()
    w.unmount()
  })
})

describe('MediaGrid thumbnails', () => {
  it('defaults to batches of 20, retries a failed thumbnail once, then shows a placeholder', async () => {
    vi.useFakeTimers()
    const { default: MediaGrid } = await import('../components/media/MediaGrid.vue')
    const observer = stubIntersectionObserver()
    const items = Array.from({ length: 30 }, (_, n) =>
      libraryEntry({ id: `lib:${String(n)}.png`, thumb_url: `/thumb/${String(n)}` }),
    )
    const w = mount(MediaGrid, { props: { items } })
    await flushPromises()
    expect(w.findAll('.tile')).toHaveLength(20)
    const img = w.find('.tile img')
    await img.trigger('error')
    vi.advanceTimersByTime(2000)
    expect(img.element.getAttribute('src')).toBe('/thumb/0?retry=1')
    await img.trigger('error')
    expect(w.findAll('.tile')[0]?.find('.no-thumb').exists()).toBe(true)
    observer.restore()
    vi.useRealTimers()
    w.unmount()
  })
})

describe('MediaGrid tick circle', () => {
  it('toggles without following the tile link (it used to open the picture)', async () => {
    const { default: MediaGrid } = await import('../components/media/MediaGrid.vue')
    const w = mount(MediaGrid, { props: { items: ITEMS, checkboxes: true } })
    const click = new MouseEvent('click', { bubbles: true, cancelable: true })
    w.find('.check').element.dispatchEvent(click)
    expect(click.defaultPrevented).toBe(true)
    expect(w.emitted('toggle')).toHaveLength(1)
    expect(w.emitted('open')).toBeUndefined()
  })
})
