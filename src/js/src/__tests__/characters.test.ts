import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import type { Mode } from '../composables/composerPrefs'
import CharacterPicker from '../components/characters/CharacterPicker.vue'
import CharacterEditor from '../components/characters/CharacterEditor.vue'
import { all, one } from './dom'
import { fakeServer } from './fakeServer'
import type { Call } from './fakeServer'
import { character, imageModel } from './models'
import { composerSettingsKey } from '../injection'

vi.mock('../utils/shrinkPicture', () => ({ shrinkPicture: () => Promise.resolve('data:image/jpeg;base64,x') }))

const linh = character({ id: 1, name: 'Linh', description: 'red scarf', images: ['a.png'] })
const bao = character({ id: 2, name: 'Bao', adhoc: true })

// The picker's dialog is teleported to <body>: query the document, unmount after
const cards = () => all('.dialog .card')
const cardNames = () => cards().map(c => one('.name-text', c).textContent.trim())
const click = async (el: HTMLElement | undefined) => {
  el?.click()
  await flushPromises()
}

describe('CharacterPicker', () => {
  it('shows attached characters and attaches / detaches', async () => {
    const w = mount(CharacterPicker, { props: { modelValue: [1], characters: [linh, bao] }, attachTo: document.body })
    expect(w.findAll('.chip').map(c => c.text())).toEqual([expect.stringContaining('Linh')])
    expect(w.find('.chip img').attributes('src')).toBe('/api/characters/1/images/a.png')

    await w.find('.addpill').trigger('click')
    // Every character is a card; the attached one is on
    expect(cardNames()).toEqual(['Linh', 'Bao'])
    expect(cards().map(c => c.getAttribute('aria-pressed'))).toEqual(['true', 'false'])
    await click(cards()[1])
    expect(w.emitted('update:modelValue')?.[0]).toEqual([[1, 2]])
    await click(cards()[0]) // tapping an attached one detaches it
    expect(w.emitted('update:modelValue')?.[1]).toEqual([[]])

    await w.find('.chip-x').trigger('click')
    expect(w.emitted('update:modelValue')?.[2]).toEqual([[]])
    w.unmount()
  })

  it('tells same-named characters apart by where they live', async () => {
    const ownLinh = character({ id: 3, name: 'Linh', description: 'short, blue coat', adhoc: true })
    const w = mount(CharacterPicker, {
      props: { modelValue: [], characters: [linh, ownLinh] },
      attachTo: document.body,
    })
    await w.find('.addpill').trigger('click')
    expect(cards().map(c => one('.badge', c).textContent.trim())).toEqual(['Library', 'This chat'])
    expect(one('.sub', cards()[1] ?? document.body).textContent).toContain('blue coat')
    w.unmount()
  })

  it('emits edit and create', async () => {
    const w = mount(CharacterPicker, { props: { modelValue: [1], characters: [linh] }, attachTo: document.body })
    await w.find('.chip-main').trigger('click')
    expect(w.emitted('edit')?.[0]).toEqual([linh])
    await w.find('.addpill').trigger('click')
    const create = all('.dialog .actions button').find(b => b.textContent.includes('New character'))
    await click(create)
    expect(w.emitted('create')).toHaveLength(1)
    expect(cards()).toHaveLength(0) // the dialog closed for the editor
    w.unmount()
  })
})

// A characters server as the editor sees it: keeps the looks it is sent
function looksServer(...looks: { id: string; name: string; images: string[] }[]) {
  const saved = character({ id: 7, name: 'Linh', looks, look_id: looks[0]?.id ?? '', conversation_id: 'c1' })
  let made = 0
  const find = (id: string | null | undefined) => saved.looks.find(k => k.id === id)
  const requests = fakeServer(({ method, url, body }) => {
    const sent = (body ?? {}) as { name?: string; images?: string[]; look?: string; look_id?: string }
    const [, id] = /\/looks\/(\w+)$/.exec(url) ?? []
    if (url.endsWith('/looks/make')) {
      saved.looks.push({ id: 'made', name: sent.name ?? '', images: ['made.png'] })
      saved.look_id = 'made'
      return { character: structuredClone(saved), cost: 0.04, credits: null }
    }
    if (url === '/api/chat/estimate') return { estimate: null, usd: 0.04 }
    if (url.endsWith('/looks')) saved.looks.push({ id: `n${String(++made)}`, name: sent.name ?? '', images: [] })
    else if (url.endsWith('/images/from-chat')) find(sent.look)?.images.push(`img_${String(++made)}.png`)
    else if (id !== undefined && method === 'DELETE') saved.looks = saved.looks.filter(k => k.id !== id)
    else if (id !== undefined) Object.assign(find(id) ?? {}, sent)
    else if (sent.look_id !== undefined) saved.look_id = sent.look_id
    saved.images = find(saved.look_id)?.images ?? []
    return structuredClone(saved)
  })
  return { saved, requests }
}

const type = (selector: string, text: string) => {
  const input = one(HTMLElement, selector) as HTMLInputElement
  input.value = text
  input.dispatchEvent(new Event('input'))
}
const buttonCalled = (label: string) => all('.dialog button').find(b => b.textContent.trim() === label)

describe('CharacterEditor', () => {
  let requests: Call[]
  beforeEach(() => {
    requests = looksServer({ id: 'l1', name: 'Look 1', images: [] }).requests
  })

  it('creates an ad-hoc character and copies the seed image from the chat', async () => {
    const w = mount(CharacterEditor, {
      props: {
        open: false,
        conversationId: 'c1',
        seed: [{ kind: 'chat', conversationId: 'c1', file: 'g.png', preview: '/p' }],
      },
      attachTo: document.body,
    })
    await w.setProps({ open: true })
    const dialog = one('.dialog')
    expect(all('.img.pending', dialog)).toHaveLength(1)

    const name = one(HTMLInputElement, '#char-name', dialog)
    name.value = 'Linh'
    name.dispatchEvent(new Event('input'))
    const desc = one(HTMLTextAreaElement, '#char-desc', dialog)
    desc.value = 'red scarf'
    desc.dispatchEvent(new Event('input'))
    await flushPromises()
    one('.btn-primary', dialog).click()
    await flushPromises()

    // Assert on the character-creation POSTs specifically.
    const posts = requests.filter(call => call.method === 'POST')
    expect(posts[0]).toEqual({
      method: 'POST',
      url: '/api/characters',
      body: { name: 'Linh', description: 'red scarf', conversation_id: 'c1' },
    })
    expect(posts[1]).toEqual({
      method: 'POST',
      url: '/api/characters/7/images/from-chat',
      body: { conversation_id: 'c1', file: 'g.png', look: 'l1' },
    })
    expect(w.emitted('saved')?.[0]).toEqual([expect.objectContaining({ images: ['img_1.png'] })])
    w.unmount()
  })
})

describe('CharacterEditor looks', () => {
  const everyday = { id: 'a1', name: 'Everyday', images: ['a.png', 'b.png'] }
  const winter = { id: 'b2', name: 'Winter coat', images: ['w.png'] }
  const names = () => all('.looks .name').map(n => n.textContent.trim())
  const ticked = () => all('.looks .tile.on .name').map(n => n.textContent.trim())

  async function open(...looks: (typeof everyday)[]) {
    const server = looksServer(...structuredClone(looks))
    const imageInfo = ref(imageModel({ id: 'venice/refs', name: 'Refs', input_modalities: ['text', 'image'] }))
    const w = mount(CharacterEditor, {
      props: { open: false, character: structuredClone(server.saved) },
      global: { provide: { [composerSettingsKey as symbol]: { selected: { text: '' }, imageInfo } } },
      attachTo: document.body,
    })
    await w.setProps({ open: true })
    await flushPromises()
    return { w, imageInfo, ...server }
  }

  it('shows the ticked look, and saves which one is ticked, its name and its pictures', async () => {
    const { w, saved } = await open(everyday, winter)
    expect(names()).toEqual(['Everyday', 'Winter coat'])
    expect(ticked()).toEqual(['Everyday'])
    expect(all('.pictures .img')).toHaveLength(2)
    await click(one('[aria-label="Winter coat"]'))
    expect(all('.pictures .img')).toHaveLength(1)
    type('#char-look', 'Snow')
    await click(buttonCalled('Save'))
    expect(saved.look_id).toBe('b2')
    expect(saved.looks).toEqual([everyday, { ...winter, name: 'Snow' }])
    w.unmount()
  })

  it('deletes a look on save, but not one made since the editor opened', async () => {
    const { w, saved } = await open(everyday, { ...winter, images: [] })
    saved.looks.push({ id: 'late', name: 'Late', images: ['l.png'] })
    await click(one('[aria-label="Delete Winter coat"]'))
    expect(names()).toEqual(['Everyday'])
    await click(buttonCalled('Save'))
    expect(saved.looks.map(k => k.id)).toEqual(['a1', 'late'])
    w.unmount()
  })

  it('makes a look from words at the price shown, and ticks it', async () => {
    const { w, requests } = await open(everyday)
    await click(one('.looks .add'))
    await click(buttonCalled('Make with a model'))
    await vi.waitFor(() => {
      expect(one('.maker').textContent).toContain('$0.04')
    })
    type('#look-new-name', 'Navy coat')
    type('#look-change', 'a long navy coat')
    await flushPromises()
    await click(buttonCalled('Make look'))
    expect(requests.find(r => r.url === '/api/characters/7/looks/make')?.body).toEqual({
      model: 'venice/refs',
      name: 'Navy coat',
      change: 'a long navy coat',
      clothing: null,
    })
    expect(names()).toEqual(['Everyday', 'Navy coat'])
    expect(ticked()).toEqual(['Navy coat'])
    w.unmount()
  })

  it('says why a look cannot be made', async () => {
    const { w, imageInfo } = await open(everyday)
    imageInfo.value = imageModel({ id: 'm/words', name: 'Words', input_modalities: ['text'] })
    await click(one('.looks .add'))
    await click(buttonCalled('Make with a model'))
    expect(one('.maker').textContent).toContain('takes reference pictures')
    type('#look-change', 'a long navy coat')
    await flushPromises()
    expect(buttonCalled('Make look')?.hasAttribute('disabled')).toBe(true)
    w.unmount()
  })

  it('adds a look with several pictures at once, ticked', async () => {
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:p', revokeObjectURL: () => undefined }))
    const { w } = await open(everyday)
    await click(one('.looks .add'))
    const dialog = all('.dialog').at(-1) ?? document.body
    expect(buttonCalled('Add look')?.hasAttribute('disabled')).toBe(true)
    const input = one(HTMLInputElement, 'input[type=file]', dialog)
    const files = ['a', 'b', 'c'].map(n => new File(['x'], `${n}.png`, { type: 'image/png' }))
    Object.defineProperty(input, 'files', { value: files })
    input.dispatchEvent(new Event('change'))
    await flushPromises()
    await click(buttonCalled('Add look'))
    expect(names()).toEqual(['Everyday', 'Look 2'])
    expect(ticked()).toEqual(['Look 2'])
    expect(all('.pictures .img')).toHaveLength(3)
    w.unmount()
  })
})

describe('CharacterEditor Describe', () => {
  it("fills the description from the chat's story and the pictures, and saves nothing", async () => {
    const requests = fakeServer(({ url }) =>
      url === '/api/chat/describe-character' ? { description: 'Long red hair, green eyes', cost: 0.002 } : {},
    )
    const w = mount(CharacterEditor, {
      props: {
        open: false,
        story: 'c9',
        seed: [{ kind: 'chat', conversationId: 'c9', file: 'g.png', preview: '/p' }],
      },
      global: { provide: { [composerSettingsKey as symbol]: { selected: { text: 't/model' } } } },
      attachTo: document.body,
    })
    await w.setProps({ open: true })
    const dialog = one('.dialog')
    const name = one(HTMLInputElement, '#char-name', dialog)
    name.value = 'Charlotte'
    name.dispatchEvent(new Event('input'))
    await flushPromises()
    one('.fhead button', dialog).click()
    await flushPromises()
    expect(one(HTMLTextAreaElement, '#char-desc', dialog).value).toBe('Long red hair, green eyes')
    const asked = requests.find(r => r.url === '/api/chat/describe-character')
    expect(asked?.body).toEqual({
      model: 't/model',
      name: 'Charlotte',
      conversation_id: 'c9',
      pictures: ['data:image/jpeg;base64,x'],
    })
    expect(requests.some(r => r.method === 'POST' && r.url === '/api/characters')).toBe(false)
    w.unmount()
  })

  it('is greyed out with no picture and no chat: there is nothing to describe them from', async () => {
    fakeServer(() => ({}))
    const w = mount(CharacterEditor, {
      props: { open: false },
      global: { provide: { [composerSettingsKey as symbol]: { selected: { text: 't/model' } } } },
      attachTo: document.body,
    })
    await w.setProps({ open: true })
    const button = one(HTMLButtonElement, '.fhead button', one('.dialog'))
    expect(button.disabled).toBe(true)
    expect(button.dataset['tip']).toContain('Add a picture first')
    w.unmount()
  })
})

describe('which models can use characters', () => {
  it('chat image models: reference images or conversational', async () => {
    const { chatImageModelTakesCharacters: ok } = await import('../composables/useCharacters')
    expect(ok(imageModel({ id: 'a', input_modalities: ['text', 'image'] }))).toBe(true)
    expect(ok(imageModel({ id: 'b', input_modalities: ['text'], conversational: true }))).toBe(true)
    expect(ok(imageModel({ id: 'c', input_modalities: ['text'] }))).toBe(false)
    expect(ok(null)).toBe(false)
  })

  it('the chat model picker badges image models that can', async () => {
    const { nextTick } = await import('vue')
    const ModelPicker = (await import('../components/chat/ModelPicker.vue')).default
    const w = mount(ModelPicker, {
      props: {
        kind: 'image',
        label: 'Image',
        modelValue: '',
        models: [
          imageModel({ id: 'a/refs', name: 'Refs', input_modalities: ['text', 'image'] }),
          imageModel({ id: 'b/prompt', name: 'Prompt only', input_modalities: ['text'] }),
        ],
      },
      attachTo: document.body,
    })
    await w.find('.picker-btn').trigger('click')
    await nextTick()
    const badged = w.findAll('.picker-item').filter(i => i.find('.dot.characters').exists())
    expect(badged.map(i => i.find('.item-name').text())).toEqual(['Refs'])
    w.unmount()
  })
})

describe('useChatCharacters reloads for the open chat', () => {
  it("asks for a chat's own characters once the chat is known (a refresh opens it after the first load)", async () => {
    vi.resetModules()
    const fetchCharacters = vi.fn(({ conversationId }: { conversationId?: string }) =>
      Promise.resolve(conversationId ? [character({ id: 1, name: 'Ad hoc', conversation_id: conversationId })] : []),
    )
    vi.doMock('../composables/charactersApi', () => ({ fetchCharacters }))
    const { nextTick } = await import('vue')
    const { useChatCharacters } = await import('../composables/useChatCharacters')
    const convId = ref<string | null>(null)
    const c = useChatCharacters({
      convId,
      settings: { mode: ref<Mode>('auto') },
      ensureConversation: vi.fn(),
      showToast: vi.fn(),
    })
    await c.loadCharacters()
    expect(c.characters.value).toEqual([])
    convId.value = 'abc'
    await nextTick()
    await vi.waitFor(() => {
      expect(c.characters.value.map(x => x.name)).toEqual(['Ad hoc'])
    })
    expect(fetchCharacters).toHaveBeenLastCalledWith({ conversationId: 'abc' })
    vi.doUnmock('../composables/charactersApi')
  })
})
