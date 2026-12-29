/**
 * @ characters in Image and Video mode: picking one puts a pill in the prompt and asks for their picture; the sent prompt
 * names them with that picture's number.
 */
import { afterEach, describe, it, expect, vi } from 'vitest'
import { computed, ref } from 'vue'
import { mount } from '@vue/test-utils'
import type { VueWrapper } from '@vue/test-utils'
import StudioComposer from '../components/studio/StudioComposer.vue'
import type { ImageModel, VideoModel } from '../composables/chatModelsApi'
import type { Mode } from '../composables/composerPrefs'
import type { Attachment } from '../composables/useChatAttachments'
import { useCharacterMentions } from '../composables/useCharacterMentions'
import { writeMentions } from '../utils/characterMentions'
import { attachment, character, imageModel, videoModel } from './models'

const look = (id: string, images: string[], name = 'Look 1') => ({ id, name, images })
const mira = character({
  id: 1,
  name: 'Mira',
  looks: [look('a1', ['a.png', 'b.png', 'c.png'], 'Everyday'), look('b2', ['w.png'], 'Winter coat')],
  look_id: 'b2',
})
const tom = character({ id: 2, name: 'Old Tom', looks: [look('t1', ['t.png'])], look_id: 't1' })
const blank = character({ id: 3, name: 'Nobody', looks: [look('n1', [])], look_id: 'n1' })
const cast = [mira, tom, blank]
const of = (...looks: string[]) => ({ looks })

describe('writeMentions', () => {
  it('names a character with the number of their picture, once per look', () => {
    const pictures = [of(), of('c1_a1'), of('c2_t1'), of('c1_b2')]
    expect(writeMentions('[@c1_a1] by [@c2_t1]; [@c1_a1] smiles, then [@c1_b2]', cast, pictures)).toBe(
      'Mira (image 2) by Old Tom (image 3); Mira smiles, then Mira (image 4)',
    )
  })

  it('writes attached pictures as numbers too', () => {
    expect(writeMentions('[@c1_a1] like [@image1]', cast, [of(), of('c1_a1')])).toBe('Mira (image 2) like image 1')
  })

  it('writes just the name without pictures, and leaves other tags for the video models', () => {
    expect(writeMentions('[@c1_a1] by [@image1], [@c99_x]', cast, null)).toBe('Mira by [@image1], [@c99_x]')
  })
})

describe('useCharacterMentions', () => {
  function setup(
    model: Partial<Omit<ImageModel, 'id'>>,
    attached: Attachment[] = [],
    mode: Mode = 'image',
    room = 8,
    refMode: VideoModel['ref_mode'] = null,
  ) {
    const addFromLibrary = vi.fn()
    const showToast = vi.fn()
    const mentions = useCharacterMentions({
      settings: {
        mode: ref(mode),
        imageInfo: computed(() => imageModel({ id: 'm', input_modalities: ['text', 'image'], ...model })),
        videoInfo: computed(() => videoModel({ id: 'v', ref_mode: refMode })),
      },
      characters: ref(cast),
      attachments: ref(attached),
      room: () => room,
      addFromLibrary,
      showToast,
    })
    const added = () => addFromLibrary.mock.calls.flatMap(([items]) => (items as { id: string }[]).map(i => i.id))
    return { ...mentions, added, showToast }
  }

  it('attaches a look as one picture, the grid, even for a model that takes one', () => {
    const { attachLook, added } = setup({ max_refs: 1 })
    attachLook('c1_a1')
    expect(added()).toEqual(['look:1/a1'])
  })

  it('does not attach a look twice, and says when there is no room', () => {
    const again = setup({ max_refs: 10 }, [attachment({ looks: ['c1_a1'] })])
    again.attachLook('c1_a1')
    expect(again.added()).toEqual([])
    again.attachLook('c1_b2')
    expect(again.added()).toEqual(['look:1/b2'])
    for (const full of [setup({ max_refs: 1 }, [attachment()]), setup({}, [], 'image', 0)]) {
      full.attachLook('c1_a1')
      expect(full.added()).toEqual([])
      expect(full.showToast).toHaveBeenCalledWith(expect.stringContaining('Mira'), 'error')
    }
  })

  it('offers nothing for a model without picture input, a tool, or another mode', () => {
    expect(setup({ input_modalities: ['text'] }).mentionableImages.value).toBe(0)
    expect(setup({ tool: 'upscale' }).mentionableImages.value).toBe(0)
    expect(setup({}, [], 'auto').mentionableImages.value).toBe(0)
  })

  it('numbers only the pictures the model gets', () => {
    const sent = [attachment(), attachment({ looks: ['c1_a1'] })]
    expect(setup({}).written('[@c1_a1]', sent)).toBe('Mira (image 2)')
    expect(setup({ max_refs: 1 }).written('[@c1_a1]', sent)).toBe('Mira')
    expect(setup({}, [], 'video').written('[@c1_a1]', sent)).toBe('Mira')
  })

  it('points a video model that takes references at the picture by its tag', () => {
    const sent = [attachment({ video: true }), attachment(), attachment({ looks: ['c1_a1'] })]
    const video = setup({}, [], 'video', 8, { types: ['image', 'video'], max: 7, limits: { image: 4 } })
    expect(video.mentionableImages.value).toBe(4)
    expect(video.written('[@c1_a1] waves at [@image1]; [@c1_a1] sits', sent)).toBe(
      'Mira [@image2] waves at [@image1]; Mira sits',
    )
    video.attachLook('c1_a1')
    expect(video.added()).toEqual(['look:1/a1'])
    expect(setup({}, [], 'video', 8, { types: ['video'], max: 2 }).mentionableImages.value).toBe(0)
  })
})

describe('StudioComposer @ in Video mode', () => {
  it('offers characters to a model that takes picture references, and only those', () => {
    const refMode = { types: ['image', 'video'], max: 7 }
    const labels = (props: Record<string, unknown>) => {
      const w = mount(StudioComposer, { props: { mode: 'video', characters: cast, ...props } })
      const shown = w.find('.clip.at').exists()
      w.unmount()
      return shown
    }
    expect(labels({ refMode, mentionableImages: 7 })).toBe(true)
    expect(labels({ refMode: { types: ['video'], max: 2 }, mentionableImages: 0 })).toBe(false)
    expect(labels({ refMode: null })).toBe(false)
  })
})

describe('StudioComposer @ in Image mode', () => {
  let wrapper: VueWrapper | undefined
  afterEach(() => wrapper?.unmount())

  function make(props: Record<string, unknown> = {}) {
    const w = mount(StudioComposer, {
      attachTo: document.body,
      props: { mode: 'image', mentionableImages: 4, characters: cast, ...props },
    })
    wrapper = w
    return w
  }
  // What a browser does for a typed character: keydown, then the text lands at the caret, then input
  async function type(w: ReturnType<typeof make>, text: string) {
    const box = w.find<HTMLElement>('.ed')
    box.element.focus()
    for (const key of text) {
      await box.trigger('keydown', { key })
      const selection = window.getSelection()
      const last = box.element.lastChild
      if (last instanceof Text) last.appendData(key)
      else box.element.append(key)
      selection?.selectAllChildren(box.element)
      const end = box.element.lastChild
      if (end) selection?.collapse(end, end.textContent?.length ?? 0)
      await box.trigger('input')
    }
  }
  const labels = (w: ReturnType<typeof make>) => w.findAll('.atmenu button').map(b => b.text())

  it('offers every look with pictures, the chosen one first, then the attached pictures', async () => {
    const w = make({ attachments: [attachment()] })
    await w.find('.clip.at').trigger('click')
    expect(labels(w)).toEqual(['Mira / Winter coat', 'Mira / Everyday', 'Old Tom', 'Image 1'])
  })

  it('narrows as the name is typed; Enter picks and replaces what was typed', async () => {
    const w = make()
    await type(w, 'see @tom')
    expect(labels(w)).toEqual(['Old Tom'])
    await w.find('.ed').trigger('keydown', { key: 'Enter' })
    expect(w.emitted('send')).toBeUndefined()
    expect(w.emitted('mention-look')).toEqual([['c2_t1']])
    expect(String(w.emitted('update:draft')?.at(-1)?.[0]).trim()).toBe('see [@c2_t1]')
  })

  it('leaves an @ that matches nothing as text, and Enter sends', async () => {
    const w = make()
    await type(w, 'logo @xyz')
    expect(w.find('.atmenu').exists()).toBe(false)
    expect(w.emitted('update:draft')?.at(-1)?.[0]).toBe('logo @xyz')
    await w.find('.ed').trigger('keydown', { key: 'Enter' })
    expect(w.emitted('send')).toHaveLength(1)
  })

  it('keeps the text and caret in place while pictures attach', async () => {
    const w = make({ draft: 'hi [@c2_t1]' })
    const before = w.find('.ed .pill').element
    await w.setProps({ attachments: [attachment()] })
    expect(w.find('.ed .pill').element).toBe(before)
  })

  it('has no @ for a model that takes no pictures, and still shows the name in another mode', () => {
    expect(make({ mentionableImages: 0 }).find('.clip.at').exists()).toBe(false)
    wrapper?.unmount()
    expect(make({ mode: 'auto', mentionableImages: 0, draft: '[@c2_t1]' }).find('.ed .pill').text()).toBe('Old Tom')
  })
})
