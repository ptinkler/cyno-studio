import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { copyText } from '../composables/useClipboard'
import { nextTick } from 'vue'
import ModelPicker from '../components/chat/ModelPicker.vue'
import { useModelFavourites } from '../composables/useModelFavourites'
import { useModelFilters } from '../composables/useModelFilters'
import { useShowHidden } from '../composables/useShowHidden'
import { imageModel, mediaCard, textModel, videoModel, uiMessage } from './models'
import { sortModels } from '../utils/modelTraits'
import type { MediaCard } from '../composables/chatConversationsApi'
import { chatModelsKey } from '../injection'
import { storedJson } from './dom'
import type { Wrapper } from './dom'
import { asRecord } from '../utils/storage'

const MODELS = [
  imageModel({ id: 'a/alpha', name: 'Alpha' }),
  imageModel({ id: 'b/beta', name: 'Beta' }),
  imageModel({ id: 'c/gamma', name: 'Gamma' }),
]

async function openPicker(props: Record<string, unknown> = {}) {
  const wrapper = mount(ModelPicker, {
    props: { models: MODELS, label: 'Image', kind: 'image', modelValue: '', ...props },
    attachTo: document.body,
  })
  await wrapper.find('.picker-btn').trigger('click')
  await nextTick()
  return wrapper
}

const names = (w: Wrapper) => w.findAll('.picker-item .item-name').map(n => n.text())
// The filter menu opens from the Filters button (when the list has anything to filter by)
async function openFilters<W extends Wrapper>(w: W): Promise<W> {
  if (!w.find('.fpanel').exists() && w.find('.filters-btn').exists()) await w.find('.filters-btn').trigger('click')
  return w
}
const sections = (w: Wrapper) => w.findAll('.picker-section').map(n => n.text())

describe('ModelPicker favourites', () => {
  beforeEach(() => {
    const { favourites } = useModelFavourites()
    favourites.text.splice(0)
    favourites.image.splice(0)
    favourites.video.splice(0)
    localStorage.clear()
  })

  it('shows no section headings until something is starred', async () => {
    const w = await openPicker()
    expect(sections(w)).toEqual([])
    expect(names(w)).toEqual(['None', 'Alpha', 'Beta', 'Gamma'])
    w.unmount()
  })

  it('starring pins a model into a Favourites section above the rest', async () => {
    const w = await openPicker()
    await w.findAll('.star')[2]?.trigger('click') // Gamma
    expect(sections(w)).toEqual(['Favourites', 'All models'])
    expect(names(w)).toEqual(['Gamma', 'None', 'Alpha', 'Beta'])
    expect(asRecord(storedJson('chat.favourites'))['image']).toEqual(['c/gamma'])
    // starring doesn't select the model or close the picker
    expect(w.emitted('update:modelValue')).toBeUndefined()
    expect(w.find('.picker-pop').exists()).toBe(true)
    w.unmount()
  })

  it('unstarring moves it back', async () => {
    useModelFavourites().toggleFavourite('image', 'b/beta')
    const w = await openPicker()
    expect(names(w)[0]).toBe('Beta')
    await w.find('.star.on').trigger('click')
    expect(names(w)).toEqual(['None', 'Alpha', 'Beta', 'Gamma'])
    w.unmount()
  })

  it('favourites are per kind and search filters them too', async () => {
    const { toggleFavourite } = useModelFavourites()
    toggleFavourite('image', 'a/alpha')
    toggleFavourite('text', 'b/beta')
    const w = await openPicker()
    expect(names(w)[0]).toBe('Alpha')
    await w.find('.picker-search').setValue('gam')
    expect(sections(w)).toEqual([])
    expect(names(w)).toEqual(['Gamma'])
    w.unmount()
  })

  it('skips favourites no longer in the catalogue', async () => {
    useModelFavourites().toggleFavourite('image', 'gone/model')
    const w = await openPicker()
    expect(sections(w)).toEqual([])
    w.unmount()
  })
})

import ChatMessage from '../components/chat/ChatMessage.vue'

describe('ChatMessage user actions', () => {
  const msg = uiMessage({ id: 5, role: 'user', content: 'hello' })

  it('Retry emits resend without opening the editor', async () => {
    const w = mount(ChatMessage, { props: { message: msg, convId: 'c1', canEdit: true, canResend: true } })
    await w.find('button[data-tip^="Send it again"]').trigger('click')
    expect(w.emitted('resend')).toHaveLength(1)
    expect(w.find('.edit-box').exists()).toBe(false)
  })

  it('hides Edit and Retry while a reply is streaming, but keeps Copy', () => {
    const w = mount(ChatMessage, { props: { message: msg, convId: 'c1', canEdit: false } })
    const labels = w.findAll('.user-actions button').map(b => b.attributes('data-tip'))
    expect(labels).toEqual(['Copy prompt'])
  })

  it('Copy puts the prompt on the clipboard and shows feedback', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const w = mount(ChatMessage, { props: { message: msg, convId: 'c1', canEdit: true } })
    await w.find('button[data-tip="Copy prompt"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('hello')
    expect(w.find('button[data-tip="Copy prompt"] use').attributes('href')).toBe('#s-check')
  })

  it("the picture's ⓘ copies the prompt sent to the image model", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const reply = uiMessage({
      id: 6,
      role: 'assistant',
      content: 'Here',
      status: 'done',
      media: [
        {
          id: 'm1',
          kind: 'image',
          source: 'generated',
          status: 'done',
          file: 'a.png',
          model: 'x/seedream',
          prompt: 'a red fox, dusk',
        },
      ],
    })
    const w = mount(ChatMessage, { props: { message: reply, convId: 'c1' } })
    await w.find('button[aria-label="How it was made"]').trigger('click')
    const copy = () => w.find('.info-pop button[data-tip="Copy prompt"]')
    await copy().trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('a red fox, dusk')
    expect(copy().classes()).toContain('on')
    expect(copy().find('use').attributes('href')).toBe('#s-check')
  })
})

describe('copyText without the Clipboard API', () => {
  it('says it could not copy (plain HTTP has no clipboard) instead of throwing', async () => {
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })
    expect(await copyText('hi')).toBe(false)
  })
})

describe('Failed media card', () => {
  const failed = uiMessage({
    id: 7,
    role: 'assistant',
    content: 'Here goes.',
    status: 'done',
    media: [
      {
        id: 'm1',
        kind: 'image',
        source: 'generated',
        status: 'error',
        moderated: true,
        error: 'flagged',
        prompt: 'a lighthouse',
        model: 'x/strict',
      },
    ],
  })
  const provide = {
    [chatModelsKey]: {
      text: [],
      image: [imageModel({ id: 'x/strict', name: 'Strict' }), imageModel({ id: 'y/lenient', name: 'Lenient' })],
      video: [],
      audio: [],
    },
  }

  it('labels moderation blocks and offers Retry / another model', async () => {
    const w = mount(ChatMessage, {
      props: { message: failed, convId: 'c1' },
      global: { provide },
      attachTo: document.body,
    })
    expect(w.find('.media-error strong').text()).toContain('blocked by moderation')
    await w.find('button[aria-label="Try again"]').trigger('click')
    expect(w.emitted('regenerate')?.[0]).toEqual([{ mediaId: 'm1', model: null }])

    await w.find('button[aria-label="Try another model"]').trigger('click')
    const items = w.findAll('.picker-item')
    expect(items.map(i => i.find('.item-name').text())).toEqual(['Strict', 'Lenient']) // no "None"
    await items[1]?.trigger('click')
    expect(w.emitted('regenerate')?.[1]).toEqual([{ mediaId: 'm1', model: 'y/lenient' }])
    w.unmount()
  })

  it('hides the actions while the reply is still streaming', () => {
    const w = mount(ChatMessage, {
      props: { message: uiMessage({ ...failed, status: 'streaming' }), convId: 'c1' },
      global: { provide },
    })
    expect(w.find('.error-actions').exists()).toBe(false)
  })
})

describe('Media note lines in replies', () => {
  const reply = (content: string, media: MediaCard[] = []) => uiMessage({ id: 9, role: 'assistant', content, media })
  const img = [mediaCard({ id: 'm1', file: 'a.png', model: 'x/y', prompt: 'p' })]

  it('hides a reply that is only a [generated image: …] line, leaving the image', () => {
    const w = mount(ChatMessage, {
      props: { message: reply('[generated image: Photorealistic gym scene, long prompt…]', img), convId: 'c' },
    })
    expect(w.find('.markdown').exists()).toBe(false)
    expect(w.find('.media-item img').exists()).toBe(true)
    expect(w.find('.text-bar button[data-tip="Copy reply"]').exists()).toBe(false)
  })

  it('keeps the story and drops only the note lines', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const w = mount(ChatMessage, {
      props: { message: reply('She laughed.\n\n[generated image: a gym]\n\nThe end.', img), convId: 'c' },
    })
    expect(w.find('.markdown').text()).toBe('She laughed.\nThe end.')
    await w.find('.text-bar .iconbtn').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('She laughed.\n\nThe end.')
  })

  it('leaves ordinary bracketed text alone', () => {
    const w = mount(ChatMessage, { props: { message: reply('[Chapter 2] She smiled.'), convId: 'c' } })
    expect(w.find('.markdown').text()).toBe('[Chapter 2] She smiled.')
  })
})

describe('ModelPicker provider & tag filters', () => {
  const MIXED = [
    videoModel({ id: 'pollo/a', name: 'Pollo A', tags: ['img2vid', 'audio'] }),
    videoModel({ id: 'pollo/b', name: 'Pollo B', tags: ['img2vid'] }),
    videoModel({ id: 'google/g', name: 'Gemini', tags: ['text2vid'] }),
    videoModel({ id: 'qwen/q', name: 'Qwen OR', tags: ['img2vid'] }),
  ]
  const providerChips = (w: Wrapper) =>
    w.findAll('.frow.provider').map(c => `${c.find('.fpill').text()} ${c.find('.fn').text()}`)
  const tagChips = (w: Wrapper) => w.findAll('.frow.tag').map(c => `${c.find('.fpill').text()} ${c.find('.fn').text()}`)
  const modelNames = (w: Wrapper) => names(w).filter(n => n !== 'None')
  const openVid = async (props: Record<string, unknown> = {}) =>
    openFilters(await openPicker({ kind: 'video', models: MIXED, ...props }))

  beforeEach(() => {
    const { favourites } = useModelFavourites()
    favourites.image.splice(0)
    favourites.video.splice(0)
    useModelFilters().clear('video')
    useModelFilters().clear('image')
    localStorage.clear()
  })

  it('shows no provider chips when every model is from one provider', async () => {
    const w = await openPicker() // default MODELS are all OpenRouter
    expect(providerChips(w)).toEqual([])
    w.unmount()
  })

  it('has a Filters button that opens the menu (and counts what is ticked)', async () => {
    const w = await openPicker({ kind: 'video', models: MIXED })
    expect(w.find('.fpanel').exists()).toBe(false)
    await w.find('.filters-btn').trigger('click')
    expect(w.find('.fpanel').exists()).toBe(true)
    await w.findAll('.frow.provider input')[0]?.setValue(true)
    await w.findAll('.frow.tag input')[0]?.setValue(true)
    expect(w.find('.filters-n').text()).toBe('2')
    expect(w.findAll('.achip').map(c => c.text().replace(/\s+/g, ' '))).toEqual(['Pollo', 'Image→Video'])
    await w.find('.achip').trigger('click') // remove a pick from its chip
    expect(w.find('.filters-n').text()).toBe('1')
    w.unmount()
  })

  it('shows all providers in one list, with provider chips and per-row provider tags', async () => {
    const w = await openVid()
    expect(providerChips(w)).toEqual(['Pollo 2', 'OpenRouter 2'])
    expect(modelNames(w)).toEqual(['Pollo A', 'Pollo B', 'Gemini', 'Qwen OR'])
    expect(w.findAll('.row-provider').map(r => r.text())).toEqual(['Pollo', 'Pollo', 'OpenRouter', 'OpenRouter'])
    w.unmount()
  })

  it('a provider chip narrows the list to that provider, and persists', async () => {
    const w = await openVid()
    await w.findAll('.frow.provider input')[0]?.setValue(true) // Pollo
    expect(modelNames(w)).toEqual(['Pollo A', 'Pollo B'])
    expect(asRecord(asRecord(storedJson('models.filters'))['video'])['providers']).toEqual(['pollo'])
    w.unmount()
    // a freshly mounted picker remembers the filter
    const again = await openVid()
    expect(modelNames(again)).toEqual(['Pollo A', 'Pollo B'])
    again.unmount()
  })

  it('tag chips come from the models and narrow the list (all ticked capabilities, AND across facets)', async () => {
    const w = await openVid()
    expect(tagChips(w)).toEqual(['Image→Video 3', 'Text→Video 1', 'Makes audio 1'])
    await w.findAll('.frow.tag input')[1]?.setValue(true) // "Text→Video"
    expect(modelNames(w)).toEqual(['Gemini'])
    // add Makes audio: a model needs both, and none has
    await w.findAll('.frow.tag input')[2]?.setValue(true)
    expect(modelNames(w)).toEqual([])
    await w.findAll('.frow.tag input')[1]?.setValue(false)
    expect(modelNames(w)).toEqual(['Pollo A'])
    // narrow by provider too: AND across facets (Gemini is OpenRouter, drops out)
    await w.findAll('.frow.provider input')[0]?.setValue(true) // Pollo
    expect(modelNames(w)).toEqual(['Pollo A'])
    w.unmount()
  })

  it('Clear resets provider, tag and uncensored filters (keeping the search box)', async () => {
    const w = await openVid()
    await w.findAll('.frow.provider input')[0]?.setValue(true)
    await w.findAll('.frow.tag input')[0]?.setValue(true)
    expect(w.find('.fclear').exists()).toBe(true)
    await w.find('.fclear').trigger('click')
    expect(modelNames(w)).toEqual(['Pollo A', 'Pollo B', 'Gemini', 'Qwen OR'])
    expect(w.find('.fclear').exists()).toBe(false)
    expect(useModelFilters().hasActive('video')).toBe(false)
    w.unmount()
  })

  it('always keeps the current pick visible even when filtered out', async () => {
    const w = await openVid({ modelValue: 'google/g' }) // Gemini: OpenRouter + text2vid
    await w.findAll('.frow.provider input')[0]?.setValue(true) // Pollo only
    expect(modelNames(w)).toContain('Gemini')
    w.unmount()
  })

  it('shows the selected provider on the closed picker, at the right of the name', () => {
    const w = mount(ModelPicker, {
      props: { models: MIXED, label: 'Video', kind: 'video', modelValue: 'pollo/a' },
    })
    const tag = w.find('.picker-value .provider-tag')
    expect(tag.text()).toBe('Pollo')
    expect(tag.classes()).toContain('pollo')
    w.unmount()
  })

  it('adds a Venice chip, and only shows chips for providers that have models', async () => {
    const withVenice = [...MIXED, videoModel({ id: 'venice/v', name: 'Venice V', tags: ['img2vid'] })]
    const w = await openVid({ models: withVenice })
    expect(providerChips(w)).toEqual(['Pollo 2', 'Venice 1', 'OpenRouter 2'])
    w.unmount()
    const noPollo = await openVid({ models: withVenice.filter(m => !m.id.startsWith('pollo/')) })
    expect(providerChips(noPollo)).toEqual(['Venice 1', 'OpenRouter 2'])
    noPollo.unmount()
  })

  it('marks uncensored models in the list and on the closed picker', async () => {
    const models = [
      imageModel({ id: 'venice/lustify-v8', name: 'Venice: Lustify', uncensored: true }),
      imageModel({ id: 'venice/flux-2-pro', name: 'Venice: Flux 2 Pro' }),
    ]
    const w = await openPicker({ models })
    const badgesOf = (name: string) =>
      w
        .findAll('.picker-item')
        .find(i => i.text().includes(name))
        ?.findAll('.dot.uncensored') ?? []
    expect(badgesOf('Lustify')).toHaveLength(1)
    expect(badgesOf('Flux 2 Pro')).toHaveLength(0)
    w.unmount()
    const closed = mount(ModelPicker, {
      props: { models, label: 'Image', kind: 'image', modelValue: 'venice/lustify-v8' },
    })
    // closed, the same dot sits beside the provider, named on hover
    expect(closed.find('.picker-label .dot.uncensored').exists()).toBe(true)
    closed.unmount()
  })

  it('shows Venice TEE and E2EE levels as their own dots', async () => {
    const models = [
      imageModel({ id: 'venice/enc', name: 'Venice: Enc', privacy: 'e2ee' }),
      imageModel({ id: 'venice/enclave', name: 'Venice: Enclave', privacy: 'tee' }),
    ]
    const w = await openPicker({ models })
    const item = (name: string) => w.findAll('.picker-item').find(i => i.text().includes(name))
    expect(item('Enc')?.find('.dot.e2ee').exists()).toBe(true)
    expect(item('Enclave')?.find('.dot.tee').exists()).toBe(true)
    w.unmount()
  })

  it('shows Venice privacy levels in the list and on the closed picker', async () => {
    const models = [
      imageModel({ id: 'venice/lustify-v8', name: 'Venice: Lustify', privacy: 'private' }),
      imageModel({ id: 'venice/flux-2-pro', name: 'Venice: Flux 2 Pro', privacy: 'anonymized' }),
      imageModel({ id: 'venice/other', name: 'Venice: Other' }),
    ]
    const w = await openPicker({ models })
    const item = (name: string) => w.findAll('.picker-item').find(i => i.text().includes(name))
    // dots on the row's second line, named on hover (the closed box has icons)
    expect(item('Lustify')?.find('.dot.private').exists()).toBe(true)
    expect(item('Flux 2 Pro')?.find('.dot.anonymized').exists()).toBe(true)
    expect(item('Other')?.find('.dot.private, .dot.anonymized').exists()).toBe(false)
    w.unmount()
    const closed = mount(ModelPicker, {
      props: { models, label: 'Image', kind: 'image', modelValue: 'venice/lustify-v8' },
    })
    expect(closed.find('.picker-label .dot.private').exists()).toBe(true)
    closed.unmount()
  })
})

describe('ModelPicker row badges', () => {
  it('shows every capability as a coloured dot in a fixed order, the pills on hover; the length as text', async () => {
    const models = [
      videoModel({
        id: 'pollo/many',
        name: 'Many',
        tags: ['audio', 'motion', 'text2vid', 'img2vid'],
        durations: [4, 15],
      }),
    ]
    const w = await openPicker({ kind: 'video', models })
    const many = w.findAll('.picker-item').find(i => i.find('.item-name').text() === 'Many')
    const dots = many?.findAll('.dots .dot') ?? []
    // the catalogue's order, whatever order the model lists them in
    expect(dots.map(d => d.classes())).toHaveLength(4)
    // hovering the dots as a whole shows them as pills, with full names, in the catalogue's order
    await many?.find('.dots').trigger('mouseenter')
    expect([...document.querySelectorAll('.dots-peek .item-badge')].map(p => p.textContent)).toEqual([
      'Image→Video',
      'Text→Video',
      'Motion / recast',
      'Makes audio',
    ])
    await many?.find('.dots').trigger('mouseleave')
    expect(document.querySelector('.dots-peek')).toBeNull()
    expect(new Set(dots.map(d => d.attributes('style'))).size).toBe(4)
    expect(many?.find('.item-caps .item-badge.duration').text()).toBe('4–15s')
    w.unmount()
  })
})

describe('ModelPicker uncensored, privacy and price order', () => {
  const CATALOGUE = [
    imageModel({
      id: 'venice/lustify-v8',
      name: 'Venice: Lustify',
      uncensored: true,
      privacy: 'private',
      price: { usd: 0.03, basis: '' },
    }),
    imageModel({
      id: 'venice/flux-2-pro',
      name: 'Venice: Flux 2 Pro',
      privacy: 'anonymized',
      price: { usd: 0.01, basis: '' },
    }),
    imageModel({ id: 'or/img', name: 'OpenRouter Img' }),
  ]
  const listed = (w: { findAll: (s: string) => { text: () => string }[] }) =>
    w
      .findAll('.item-name')
      .map(n => n.text())
      .filter(n => n !== 'None')
  const open = async () => {
    const w = mount(ModelPicker, {
      attachTo: document.body,
      props: { models: CATALOGUE, label: 'Image', kind: 'image' },
    })
    await w.find('.picker-btn').trigger('click')
    await openFilters(w)
    return w
  }
  beforeEach(() => {
    localStorage.clear()
    useModelFilters().clear('image')
    useModelFilters().setSort('image', 'default')
  })

  it('offers Uncensored as a capability, first, with its count', async () => {
    const w = await open()
    const first = w.findAll('.frow.tag')[0]
    expect(first?.text()).toContain('Uncensored')
    expect(first?.find('.fn').text()).toBe('1')
    await first?.find('input').setValue(true)
    expect(listed(w)).toEqual(['Lustify'])
    w.unmount()
  })

  it('has a Privacy group: a model needs one of the levels ticked', async () => {
    const w = await open()
    expect(w.findAll('.frow.privacy').map(r => r.find('.fpill').text())).toEqual(['Private', 'Anonymized'])
    await w.findAll('.frow.privacy')[1]?.find('input').setValue(true)
    expect(listed(w)).toEqual(['Flux 2 Pro'])
    await w.findAll('.frow.privacy')[0]?.find('input').setValue(true)
    expect(listed(w)).toEqual(['Lustify', 'Flux 2 Pro'])
    w.unmount()
  })

  it('sorts from its own ⇅ menu: Price for cheapest first, again for priciest; unknown prices last', async () => {
    const w = await open()
    expect(w.find('.fpanel').text()).not.toContain('Sort') // not part of the filters
    await w.find('.sort-btn').trigger('click')
    const price = () => w.findAll('.sort-row').find(b => b.text().startsWith('Price'))
    await price()?.trigger('click')
    expect(price()?.text()).toContain('↑')
    expect(listed(w)).toEqual(['Flux 2 Pro', 'Lustify', 'OpenRouter Img'])
    await price()?.trigger('click')
    expect(price()?.text()).toContain('↓')
    expect(listed(w)).toEqual(['Lustify', 'Flux 2 Pro', 'OpenRouter Img'])
    // lit while sorted, saying how
    expect(w.find('.sort-btn').classes()).toContain('on')
    expect(w.find('.sort-btn').attributes('data-tip')).toBe('Sorted by price, priciest first')
    w.unmount()
  })

  it('sorts by name without the provider in front, A–Z then Z–A', () => {
    const models = [
      imageModel({ id: 'venice/b', name: 'Venice: Beta' }),
      imageModel({ id: 'or/a', name: 'Alpha' }),
      imageModel({ id: 'venice/c', name: 'Venice: Gamma' }),
    ]
    expect(sortModels(models, 'name-asc').map(m => m.name)).toEqual(['Alpha', 'Venice: Beta', 'Venice: Gamma'])
    expect(sortModels(models, 'name-desc').map(m => m.name)).toEqual(['Venice: Gamma', 'Venice: Beta', 'Alpha'])
  })

  it("puts a router's unknown price (-1) last, not first", () => {
    const router = textModel({ id: 'openrouter/auto', prompt_price: -1, completion_price: -1 })
    const cheap = textModel({ id: 'x/cheap', prompt_price: 1e-7, completion_price: 2e-7 })
    expect(sortModels([router, cheap], 'price-asc').map(m => m.id)).toEqual(['x/cheap', 'openrouter/auto'])
  })

  it('can hide the free models, counting them', async () => {
    const models = [
      textModel({ id: 'or/free', name: 'Free one', prompt_price: 0, completion_price: 0 }),
      textModel({ id: 'or/paid', name: 'Paid one', prompt_price: 1e-7, completion_price: 2e-7 }),
    ]
    const w = mount(ModelPicker, { attachTo: document.body, props: { models, label: 'Chat', kind: 'text' } })
    await w.find('.picker-btn').trigger('click')
    await openFilters(w)
    expect(w.find('.hide-free .fn').text()).toBe('1')
    await w.find('.hide-free input').setValue(true)
    expect(listed(w)).toEqual(['Paid one'])
    useModelFilters().clear('text')
    w.unmount()
  })

  it('leaves out Uncensored and Privacy when no model has them', async () => {
    const w = mount(ModelPicker, {
      attachTo: document.body,
      props: { models: CATALOGUE.slice(2), label: 'Image', kind: 'image' },
    })
    await w.find('.picker-btn').trigger('click')
    await openFilters(w)
    expect(w.text()).not.toContain('Uncensored')
    expect(w.find('.frow.privacy').exists()).toBe(false)
    w.unmount()
  })
})

describe('ModelPicker prices', () => {
  it('shows Venice per-image and quoted video prices', async () => {
    const img = mount(ModelPicker, {
      attachTo: document.body,
      props: {
        label: 'Image',
        kind: 'image',
        models: [
          imageModel({ id: 'venice/a', name: 'A', price: { usd: 0.05, basis: '' } }),
          imageModel({ id: 'venice/b', name: 'B', price: { usd: 0.1, basis: '1K' } }),
        ],
      },
    })
    await img.find('.picker-btn').trigger('click')
    expect(img.findAll('.item-price').map(b => b.text())).toEqual(['$0.05', '$0.10'])
    img.unmount()
    const vid = mount(ModelPicker, {
      attachTo: document.body,
      props: {
        label: 'Video',
        kind: 'video',
        models: [imageModel({ id: 'venice/v', name: 'V', price: { usd: 0.65, basis: '5s · 720p' } })],
      },
    })
    await vid.find('.picker-btn').trigger('click')
    const badge = vid.findAll('.item-price').find(b => b.text() === '$0.65')
    expect(badge?.attributes('data-tip')).toContain('5s · 720p')
    vid.unmount()
  })
})

describe('ModelPicker pop-up placement', () => {
  it("floats next to its button and fits the window, so a scrolling sidebar can't clip it", async () => {
    const w = mount(ModelPicker, {
      attachTo: document.body,
      props: {
        models: [imageModel({ id: 'a/b', name: 'A' })],
        label: 'Chat',
        kind: 'text',
      },
    })
    vi.spyOn(w.find('.model-picker').element, 'getBoundingClientRect').mockReturnValue({
      left: 900,
      right: 1180,
      top: 100,
      bottom: 140,
      width: 280,
      height: 40,
      x: 900,
      y: 100,
      toJSON: () => ({}),
    })
    Object.assign(window, { innerWidth: 1200, innerHeight: 800 })
    await w.find('.picker-btn').trigger('click')
    const style = w.find('.picker-pop').attributes('style')
    expect(style).toContain('top: 146px')
    expect(style).toContain('left: 772px') // pulled in so the 420px pop-up stays on screen
    w.unmount()
  })
})

describe('ModelPicker hidden models', () => {
  const WITH_HIDDEN = [
    imageModel({ id: 'pollo/seedream', name: 'Pollo: Seedream 5.0 Lite' }),
    imageModel({
      id: 'pollo/seedreampro',
      name: 'Pollo: Seedream 5.0 Pro',
      hidden: 'Not enabled for API access on this key (403)',
    }),
  ]
  const modelNames = (w: Wrapper) => names(w).filter(n => n !== 'None')

  beforeEach(() => {
    localStorage.clear()
    useShowHidden().showHidden.value = false
  })

  it('hides them until "Show hidden" is ticked, then badges them', async () => {
    const w = await openFilters(await openPicker({ models: WITH_HIDDEN, modelValue: 'pollo/seedream' }))
    expect(modelNames(w)).toEqual(['Seedream 5.0 Lite'])
    expect(w.find('.show-hidden .fn').text()).toBe('1')
    await w.find('.show-hidden input').setValue(true)
    expect(modelNames(w)).toEqual(['Seedream 5.0 Lite', 'Seedream 5.0 Pro'])
    const badge = w.findAll('.item-badge').find(b => b.text() === 'Hidden')
    expect(badge?.attributes('data-tip')).toContain('403')
    w.unmount()
  })

  it('keeps a hidden model that is already selected', async () => {
    const w = await openPicker({ models: WITH_HIDDEN, modelValue: 'pollo/seedreampro' })
    expect(modelNames(w)).toEqual(['Seedream 5.0 Lite', 'Seedream 5.0 Pro'])
    w.unmount()
  })

  it('has no checkbox when nothing is hidden', async () => {
    const w = await openPicker()
    expect(w.find('.show-hidden').exists()).toBe(false)
    w.unmount()
  })
})
