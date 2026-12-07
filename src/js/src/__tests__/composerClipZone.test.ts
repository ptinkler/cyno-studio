/**
 * StudioComposer in Audio mode on a voice-clone model: a drop zone for the voice to copy, gone once a clip is attached.
 */
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { attachment } from './models'

import StudioComposer from '../components/studio/StudioComposer.vue'

const make = (props: Record<string, unknown>) => mount(StudioComposer, { props: { mode: 'audio', ...props } })

describe('voice clip drop zone', () => {
  it('shows in Audio mode when the model takes a clip', () => {
    expect(make({ audioInput: true }).find('.clipzone').exists()).toBe(true)
  })

  it('stays away when the model takes no clip, or in another mode', () => {
    expect(make({ audioInput: false }).find('.clipzone').exists()).toBe(false)
    expect(make({ audioInput: true, mode: 'video' }).find('.clipzone').exists()).toBe(false)
  })

  it('goes once a clip is attached', () => {
    const w = make({ audioInput: true, attachments: [attachment({ key: 'a1', audio: true })] })
    expect(w.find('.clipzone').exists()).toBe(false)
  })

  it('passes a dropped audio file on', async () => {
    const w = make({ audioInput: true })
    const file = new File(['x'], 'voice.mp3', { type: 'audio/mpeg' })
    await w.find('.clipzone').trigger('drop', { dataTransfer: { files: [file] } })
    expect(w.emitted('files')).toEqual([[[file]]])
  })
})

describe('speech-to-text clip drop zone', () => {
  it('takes audio or video, says what it is for, and needs no prompt', () => {
    const w = make({ clipInput: true })
    expect(w.find('.clipzone').text()).toContain('the clip to transcribe')
    expect(w.find('.clipzone input').attributes('accept')).toBe('audio/*,video/*')
    expect(w.find('.ed').attributes('data-placeholder')).toBe('Nothing to type: send to transcribe the clip')
  })

  it('goes once an audio or a video clip is attached', () => {
    for (const clip of [{ audio: true }, { video: true }]) {
      const w = make({ clipInput: true, attachments: [attachment({ key: 'c1', ...clip })] })
      expect(w.find('.clipzone').exists()).toBe(false)
    }
  })
})

describe('clip drop zone click', () => {
  it('opens the media library instead of the file chooser', async () => {
    const w = make({ clipInput: true })
    expect(w.find('.clipzone').text()).toContain('choose from your media')
    await w.find('.clipzone').trigger('click')
    expect(w.emitted('library')).toHaveLength(1)
  })
})
