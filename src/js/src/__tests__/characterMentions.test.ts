/**
 * @ characters in Image mode: picking one puts a pill in the prompt and asks for their pictures; the sent prompt
 * names them with their pictures' numbers.
 */
import { afterEach, describe, it, expect, vi } from 'vitest'
import { computed, ref } from 'vue'
import { mount } from '@vue/test-utils'
import type { VueWrapper } from '@vue/test-utils'
import StudioComposer from '../components/studio/StudioComposer.vue'
import type { Character } from '../composables/charactersApi'
import type { ImageModel } from '../composables/chatModelsApi'
import type { Mode } from '../composables/composerPrefs'
import type { Attachment } from '../composables/useChatAttachments'
import { useCharacterMentions } from '../composables/useCharacterMentions'
import { writeMentions } from '../utils/characterMentions'
import { attachment, imageModel } from './models'

const character = (id: number, name: string, images: string[]): Character => ({
  id,
  name,
  description: '',
  images,
  conversation_id: null,
  adhoc: false,
  created_at: null,
  updated_at: null,
})
const mira = character(1, 'Mira', ['a.png', 'b.png', 'c.png'])
const tom = character(2, 'Old Tom', ['t.png'])
const blank = character(3, 'Nobody', [])
const cast = [mira, tom, blank]
const of = (...characters: number[]) => ({ characters })

describe('writeMentions', () => {
  it('names a character with their pictures, once', () => {
    const pictures = [of(1), of(1), of(1), of(2)]
    expect(writeMentions('[@c1] hands a sword to [@c2]; [@c1] smiles', cast, pictures)).toBe(
      'Mira (images 1 to 3) hands a sword to Old Tom (image 4); Mira smiles',
    )
  })

  it('counts every picture sent, and lists numbers that are not in a row', () => {
    const pictures = [of(1), of(), of(1), of(1, 2)]
    expect(writeMentions('[@c1] and [@c2] like [@image2]', cast, pictures)).toBe(
      'Mira (images 1, 3 and 4) and Old Tom (image 4) like image 2',
    )
  })

  it('writes just the name without pictures, and leaves other tags for the video models', () => {
    expect(writeMentions('[@c1] by [@image1], [@c99]', cast, null)).toBe('Mira by [@image1], [@c99]')
  })
})

describe('useCharacterMentions', () => {
  function setup(model: Partial<Omit<ImageModel, 'id'>>, attached: Attachment[] = [], mode: Mode = 'image', room = 8) {
    const addFromLibrary = vi.fn()
    const showToast = vi.fn()
    const mentions = useCharacterMentions({
      settings: {
        mode: ref(mode),
        imageInfo: computed(() => imageModel({ id: 'm', input_modalities: ['text', 'image'], ...model })),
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

  it('attaches the pictures that fit, main one first', () => {
    const one = setup({ max_refs: 1 })
    one.attachCharacter(1)
    expect(one.added()).toEqual(['char:1/a.png'])
    const many = setup({ max_refs: 10 }, [], 'image', 2)
    many.attachCharacter(1)
    expect(many.added()).toEqual(['char:1/a.png', 'char:1/b.png'])
  })

  it('does not attach a character twice, and says when there is no room', () => {
    const again = setup({ max_refs: 10 }, [attachment({ characters: [1] })])
    again.attachCharacter(1)
    expect(again.added()).toEqual([])
    const full = setup({ max_refs: 1 }, [attachment()])
    full.attachCharacter(1)
    expect(full.added()).toEqual([])
    expect(full.showToast).toHaveBeenCalledWith(expect.stringContaining('Mira'), 'error')
  })

  it('offers nothing for a model without picture input, a tool, or another mode', () => {
    expect(setup({ input_modalities: ['text'] }).mentionableImages.value).toBe(0)
    expect(setup({ tool: 'upscale' }).mentionableImages.value).toBe(0)
    expect(setup({}, [], 'auto').mentionableImages.value).toBe(0)
  })

  it('numbers only the pictures the model gets', () => {
    const sent = [attachment({ characters: [1] }), attachment({ characters: [1] })]
    expect(setup({ max_refs: 1 }).written('[@c1]', sent)).toBe('Mira (image 1)')
    expect(setup({}, [], 'video').written('[@c1]', sent)).toBe('Mira')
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

  it('offers characters with pictures, then the attached pictures', async () => {
    const w = make({ attachments: [attachment()] })
    await w.find('.clip.at').trigger('click')
    expect(labels(w)).toEqual(['Mira', 'Old Tom', 'Image 1'])
  })

  it('narrows as the name is typed; Enter picks and replaces what was typed', async () => {
    const w = make()
    await type(w, 'see @tom')
    expect(labels(w)).toEqual(['Old Tom'])
    await w.find('.ed').trigger('keydown', { key: 'Enter' })
    expect(w.emitted('send')).toBeUndefined()
    expect(w.emitted('mention-character')).toEqual([[2]])
    expect(String(w.emitted('update:draft')?.at(-1)?.[0]).trim()).toBe('see [@c2]')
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
    const w = make({ draft: 'hi [@c1]' })
    const before = w.find('.ed .pill').element
    await w.setProps({ attachments: [attachment()] })
    expect(w.find('.ed .pill').element).toBe(before)
  })

  it('has no @ for a model that takes no pictures, and still shows the name in another mode', () => {
    expect(make({ mentionableImages: 0 }).find('.clip.at').exists()).toBe(false)
    wrapper?.unmount()
    expect(make({ mode: 'auto', mentionableImages: 0, draft: '[@c1]' }).find('.ed .pill').text()).toBe('Mira')
  })
})
