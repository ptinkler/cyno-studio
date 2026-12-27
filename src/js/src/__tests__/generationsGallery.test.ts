/**
 * Thread galleries and Favourites are the media library with a scope fixed: a gallery shows its chat's files plus the
 * generations still running or failed; Favourites fixes ☆. And the viewer they open.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import GenerationModal from '../components/studio/GenerationModal.vue'
import StudioGenerations from '../components/studio/StudioGenerations.vue'
import MediaLibrary from '../components/media/MediaLibrary.vue'
import MediaGrid from '../components/media/MediaGrid.vue'
import * as media from '../composables/mediaApi'
import * as conversations from '../composables/chatConversationsApi'
import type { GenerationItem } from '../composables/studioTypes'
import { libraryToGeneration } from '../utils/libraryItem'
import { generationItem, libraryEntry, mediaCard, shownMessage, uiMessage } from './models'

vi.mock('../composables/mediaApi', async importOriginal => ({
  ...(await importOriginal<typeof media>()),
  fetchMediaPage: vi.fn(),
}))

vi.mock('../composables/chatConversationsApi', async importOriginal => ({
  ...(await importOriginal<typeof conversations>()),
  fetchChatMessage: vi.fn(),
}))

const page = (ids: string[]) => ({
  items: ids.map(id => libraryEntry({ id, name: `${id}.png`, message_id: 1, media_id: id })),
  total: ids.length,
  choices: { models: [], chats: [{ id: 'c1', title: 'Fox chat' }] },
  counts: { image: ids.length, video: 0, audio: 0 },
  fresh: true,
})
const lastQuery = () => vi.mocked(media.fetchMediaPage).mock.calls.at(-1)?.[0]

beforeEach(() => {
  vi.mocked(media.fetchMediaPage).mockReset()
  vi.mocked(media.fetchMediaPage).mockResolvedValue(page(['a', 'b']))
})

describe('MediaGrid live tiles and sizes', () => {
  const live = [
    generationItem({ id: 'p1', kind: 'image', status: 'pending', file: null, prompt: 'making' }),
    generationItem({ id: 'e1', kind: 'image', status: 'error', file: null, moderated: true, prompt: 'nope' }),
  ]

  it('puts running and failed generations first, and only a failed one opens', async () => {
    const w = mount(MediaGrid, { props: { items: page(['a']).items, live } })
    const tiles = w.findAll('.tile')
    expect(tiles.map(t => t.classes('state'))).toEqual([true, true, false])
    expect(tiles[0]?.text()).toContain('Creating image')
    expect(tiles[1]?.text()).toContain('Blocked')
    await tiles[0]?.trigger('click')
    await tiles[1]?.trigger('click')
    expect(w.emitted('open-live')).toEqual([[live[1]]])
  })

  it('sets the column width from the size, and keeps the small one without', () => {
    expect(mount(MediaGrid, { props: { size: 'l' } }).attributes('style')).toContain('--tile: 230px')
    expect(mount(MediaGrid).attributes('style') ?? '').not.toContain('--tile')
  })
})

describe('Favourites', () => {
  it('asks the library for starred items only and offers no ☆ toggle', async () => {
    const w = mount(MediaLibrary, { props: { scope: { favsOnly: true } } })
    await flushPromises()
    expect(lastQuery()).toMatchObject({ favourites: true })
    expect(w.find('.favs').exists()).toBe(false)
  })
})

describe('thread gallery', () => {
  const messages = [
    uiMessage({
      id: 7,
      media: [
        mediaCard({ id: 'm1', kind: 'image', source: 'generated', status: 'done', file: 'a.png' }),
        mediaCard({ id: 'm2', kind: 'image', source: 'generated', status: 'pending', file: null, prompt: 'next' }),
      ],
    }),
  ]

  it('is the library with the chat fixed, its running generation first', async () => {
    const w = mount(StudioGenerations, { props: { messages, convId: 'c1' } })
    await flushPromises()
    expect(lastQuery()).toMatchObject({ conversation: 'c1' })
    expect(w.findAll('.tile').length).toBe(3)
    expect(w.find('.tile.state').text()).toContain('Creating image')
    await w.find('[aria-label="Filter"]').trigger('click')
    const rows = w.findAll('.frow').map(r => r.find('.flabel').text())
    expect(rows).toContain('From')
    expect(rows).not.toContain('Chat')
  })

  it('asks the library again when a generation finishes', async () => {
    const w = mount(StudioGenerations, { props: { messages, convId: 'c1' } })
    await flushPromises()
    const calls = vi.mocked(media.fetchMediaPage).mock.calls.length
    const done = [
      uiMessage({
        id: 7,
        media: [
          mediaCard({ id: 'm1', kind: 'image', source: 'generated', status: 'done', file: 'a.png' }),
          mediaCard({ id: 'm2', kind: 'image', source: 'generated', status: 'done', file: 'b.png' }),
        ],
      }),
    ]
    await w.setProps({ messages: done })
    await flushPromises()
    expect(vi.mocked(media.fetchMediaPage).mock.calls.length).toBe(calls + 1)
    expect(w.find('.tile.state').exists()).toBe(false)
  })

  it('opens on Videos when the chat made only videos', async () => {
    const empty = { ...page([]), counts: { image: 0, video: 2, audio: 0 } }
    vi.mocked(media.fetchMediaPage).mockResolvedValueOnce(empty)
    mount(StudioGenerations, { props: { messages: [], convId: 'c1' } })
    await flushPromises()
    expect(lastQuery()).toMatchObject({ conversation: 'c1', kind: 'video' })
  })

  it('opens on Videos when the only thing made so far is a video still rendering', async () => {
    vi.mocked(media.fetchMediaPage).mockResolvedValue({ ...page([]), counts: { image: 0, video: 0, audio: 0 } })
    const pending = [
      uiMessage({ id: 7, media: [mediaCard({ id: 'v', kind: 'video', source: 'generated', status: 'pending' })] }),
    ]
    const w = mount(StudioGenerations, { props: { messages: pending, convId: 'c1' } })
    await flushPromises()
    expect(w.find('[role="tab"][aria-selected="true"]').text()).toContain('Videos')
  })

  it('stays where the user puts it: an empty Pictures tab picked by hand says where the videos are', async () => {
    vi.mocked(media.fetchMediaPage).mockResolvedValue({ ...page([]), counts: { image: 0, video: 2, audio: 0 } })
    const w = mount(StudioGenerations, { props: { messages: [], convId: 'c1' } })
    await flushPromises()
    await w.findAll('[role="tab"]')[0]?.trigger('click')
    await flushPromises()
    expect(lastQuery()).toMatchObject({ kind: 'image' })
    expect(w.text()).toContain('No pictures here: the videos are on their tab.')
  })

  it('a refresh while the first page comes does not leave it loading', async () => {
    const videos = { ...page([]), counts: { image: 0, video: 2, audio: 0 } }
    const answers: ((value: typeof videos) => void)[] = []
    vi.mocked(media.fetchMediaPage).mockImplementation(async () => new Promise(done => answers.push(done)))
    const w = mount(StudioGenerations, { props: { messages: [], convId: 'c1' } })
    const made = [
      uiMessage({
        id: 7,
        media: [mediaCard({ id: 'v', kind: 'video', source: 'generated', status: 'done', file: 'v.mp4' })],
      }),
    ]
    await w.setProps({ messages: made }) // the chat's messages arrive: the gallery asks again
    await flushPromises()
    expect(answers).toHaveLength(2)
    answers[0]?.(videos) // the first answer, superseded by the second
    await flushPromises()
    answers[1]?.(videos)
    await flushPromises()
    vi.mocked(media.fetchMediaPage).mockResolvedValue(videos)
    answers[2]?.(videos)
    await flushPromises()
    expect(w.text()).not.toContain('Loading')
  })

  it('a new thread with nothing saved yet does not show the whole library', () => {
    const w = mount(StudioGenerations, { props: { messages: [], convId: '' } })
    expect(w.text()).toContain('Nothing made in this thread yet.')
    expect(media.fetchMediaPage).not.toHaveBeenCalled()
  })

  it("stars through the chat, so the chat's own copy follows", async () => {
    const favouriteWith = vi.fn<(item: GenerationItem, next: boolean) => Promise<void>>().mockResolvedValue()
    const w = mount(StudioGenerations, { props: { messages, convId: 'c1', favouriteWith } })
    await flushPromises()
    await w.findAll('.badge.fav')[0]?.trigger('click')
    await flushPromises()
    expect(favouriteWith).toHaveBeenCalledWith(expect.objectContaining({ id: 'a', message_id: 1 }), true)
    expect(w.findAll('.badge.fav')[0]?.classes()).toContain('on')
  })
})

describe('viewer stepping', () => {
  const shown = (): string | undefined =>
    document.querySelector('.gm-media img')?.getAttribute('src')?.split('/').pop() ?? undefined
  const press = (key: string, target: EventTarget = window): void => {
    target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }))
  }
  const names = (n: number): string[] => ['a', 'b', 'c', 'd'].slice(0, n)

  async function openFirst(ids = names(3), total = ids.length) {
    vi.mocked(media.fetchMediaPage).mockResolvedValue({
      ...page(ids),
      total,
      items: ids.map(id => libraryEntry({ id, name: `${id}.png`, url: `/m/${id}.png`, message_id: 1, media_id: id })),
    })
    const w = mount(StudioGenerations, { props: { messages: [], convId: 'c1' }, attachTo: document.body })
    await flushPromises()
    await w.findAll('.tile')[0]?.trigger('click')
    await flushPromises()
    return w
  }

  it('steps to the next and previous tile from the open viewer, without closing it', async () => {
    const w = await openFirst()
    expect(shown()).toBe('a.png')
    expect(document.querySelector('.gm-prev')).toBeNull() // the first has nothing before it
    document.querySelector<HTMLElement>('.gm-next')?.click()
    await flushPromises()
    expect(shown()).toBe('b.png')
    document.querySelector<HTMLElement>('.gm-prev')?.click()
    await flushPromises()
    expect(shown()).toBe('a.png')
    w.unmount()
  })

  it('steps with the arrow keys, but leaves them to a playing clip', async () => {
    const w = await openFirst()
    press('ArrowRight')
    await flushPromises()
    expect(shown()).toBe('b.png')
    press('ArrowLeft')
    await flushPromises()
    expect(shown()).toBe('a.png')
    const field = document.createElement('input')
    document.body.appendChild(field)
    press('ArrowRight', field) // a text cursor moving, not a step
    await flushPromises()
    expect(shown()).toBe('a.png')
    field.remove()
    w.unmount()
  })

  it('has no Next after the last tile when everything is loaded', async () => {
    const w = await openFirst(names(2))
    press('ArrowRight')
    await flushPromises()
    expect(shown()).toBe('b.png')
    expect(document.querySelector('.gm-next')).toBeNull()
    w.unmount()
  })

  it('asks for the next page when stepping past the last tile loaded', async () => {
    const w = await openFirst(names(2), 3)
    vi.mocked(media.fetchMediaPage).mockResolvedValueOnce({
      ...page(['c']),
      total: 3,
      items: [libraryEntry({ id: 'c', name: 'c.png', url: '/m/c.png', message_id: 1, media_id: 'c' })],
    })
    press('ArrowRight')
    await flushPromises()
    press('ArrowRight') // on b, the last loaded, with one more to come
    await flushPromises()
    expect(lastQuery()).toMatchObject({ offset: 2 })
    expect(shown()).toBe('c.png')
    w.unmount()
  })
})

describe('GenerationModal teleport', () => {
  // The modal lives inside .studio in StudioView; teleporting to body (not
  // .studio) is what makes it open on first use. Regression guard for f0e306d.
  it('opens when nested inside a .studio root and item is set', async () => {
    const item = ref<GenerationItem | null>(null)
    const Parent = defineComponent({
      setup: () => () =>
        h('div', { class: 'studio' }, [h('div', 'x'), h(GenerationModal, { item: item.value, theme: 'dark' })]),
    })
    const w = mount(Parent, { attachTo: document.body })
    item.value = generationItem({ id: 'a', url: '/u', file: 'a.png', prompt: 'hi' })
    await w.vm.$nextTick()
    await w.vm.$nextTick()
    const back = document.body.querySelector('.gm-back')
    expect(back).toBeTruthy()
    expect(back?.classList.contains('studio')).toBe(true)
    w.unmount()
  })

  it('shows the failure reason and a Retry action for an errored item', () => {
    const studio = document.createElement('div')
    studio.className = 'studio'
    document.body.appendChild(studio)
    const item = generationItem({ id: 'e', status: 'error', file: null, error: 'model exploded', prompt: 'x' })
    const w = mount(GenerationModal, { props: { item, canManage: true }, attachTo: document.body })
    expect(document.body.querySelector('.gm-err-msg')?.textContent).toContain('model exploded')
    expect(document.body.querySelector('.gm-media img')).toBeFalsy() // no broken image
    const actions = [...document.body.querySelectorAll('.gm-actions .gm-btn')].map(b => b.textContent.trim())
    expect(actions.some(t => t.includes('Retry'))).toBe(true)
    expect(actions.some(t => t.includes('Download'))).toBe(false) // nothing to download
    w.unmount()
    studio.remove()
  })
})

describe('GenerationModal: the request of something opened from a gallery', () => {
  const sent = (model: string) => ({ model })
  const open = async (file: string) => {
    const entry = libraryEntry({ id: 'v', kind: 'video', source: 'generated', name: file, message_id: 7 })
    const w = mount(GenerationModal, {
      props: { item: libraryToGeneration(entry) },
      attachTo: document.body,
      global: { stubs: { RouterLink: true } },
    })
    document.body.querySelector<HTMLElement>('[aria-label="View request"]')?.click()
    await flushPromises()
    return w
  }
  const dialog = () => document.body.querySelector('.req-json, .req-error')?.textContent

  beforeEach(() => {
    const card = mediaCard({
      id: 'm1',
      kind: 'video',
      source: 'generated',
      status: 'done',
      file: 'new.mp4',
      request: sent('newer'),
      versions: [
        { file: 'old.mp4', status: 'done', request: sent('older') },
        { file: 'bare.mp4', status: 'done' },
      ],
    })
    vi.mocked(conversations.fetchChatMessage).mockResolvedValue(shownMessage({ id: 7, media: [card] }))
  })

  it.each([
    ['new.mp4', 'newer'],
    ['old.mp4', 'older'],
    ['bare.mp4', 'No request was kept'],
  ])('reads it from the message: %s', async (file, text) => {
    const w = await open(file)
    expect(conversations.fetchChatMessage).toHaveBeenCalledWith(7)
    expect(dialog()).toContain(text)
    w.unmount()
  })

  it('is not offered for an upload', () => {
    const item = libraryToGeneration(libraryEntry({ id: 'u', message_id: 7 }))
    const w = mount(GenerationModal, { props: { item }, attachTo: document.body })
    expect(document.body.querySelector('[aria-label="View request"]')).toBeNull()
    w.unmount()
  })
})
