/**
 * What the attachment picker offers in Audio mode: speech to text takes one clip (video or sound), a voice-clone
 * model one sound, and the rest keep the picture picker.
 */
import { describe, it, expect } from 'vitest'
import { computed, ref } from 'vue'
import { useAttachmentPicker } from '../composables/useAttachmentPicker'
import type { ComposerSettings } from '../composables/useComposerSettings'
import type { RefAttachment } from '../utils/refItems'
import { audioModel } from './models'

type Info = ComposerSettings['activeInfo']['value']

function picker(mode: ComposerSettings['mode']['value'], info: Info) {
  const settings: Pick<ComposerSettings, 'mode' | 'activeInfo'> = {
    mode: ref(mode),
    activeInfo: computed(() => info),
  }
  return useAttachmentPicker({ settings, attachments: ref<readonly RefAttachment[]>([]) })
}

describe('attachment picker in Audio mode', () => {
  it('speech to text: one clip, video or sound', () => {
    const p = picker('audio', audioModel({ id: 'pollo/speech2text', clip_input: true }))
    expect([p.pickerKinds.value, p.pickerMultiple.value, p.pickerTitle.value]).toEqual([
      ['video', 'audio'],
      false,
      'Choose a clip',
    ])
  })

  it('voice clone: one sound', () => {
    const p = picker('audio', audioModel({ id: 'pollo/clone', audio_input: true }))
    expect([p.pickerKinds.value, p.pickerMultiple.value]).toEqual([['audio'], false])
  })

  it('a model that takes no clip keeps the picture picker', () => {
    const p = picker('audio', audioModel({ id: 'pollo/tts' }))
    expect([p.pickerKinds.value, p.pickerMultiple.value]).toEqual([['image'], true])
  })
})
