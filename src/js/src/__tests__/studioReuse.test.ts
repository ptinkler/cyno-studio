import { describe, it, expect, beforeEach, vi } from 'vitest'
import { nextTick, reactive, ref } from 'vue'
import { useComposerSettings } from '../composables/useComposerSettings'
import type { Catalogues } from '../composables/useComposerSettings'
import { useStudioReuse } from '../composables/useStudioReuse'
import type { GenerationItem } from '../composables/studioTypes'
import { textModel, videoModel } from './models'

const catalogue = () =>
  reactive<Catalogues>({
    text: [textModel({ id: 'anthropic/claude-sonnet', supports_tools: true })],
    image: [],
    video: [
      videoModel({
        id: 'pollo/a',
        durations: [5, 10],
        resolutions: ['720p'],
        aspect_ratios: ['16:9'],
        generate_audio: true,
      }),
      videoModel({
        id: 'pollo/b',
        durations: [4, 8],
        resolutions: ['480p', '1080p'],
        aspect_ratios: ['16:9', '1:1'],
        generate_audio: true,
        modes: ['std', 'pro'],
      }),
    ],
    audio: [],
  })

const addChatMedia = vi.fn(() => true)
const attachments = { clearAttachments: vi.fn(), addChatMedia, addChatImage: () => true }

describe('Use settings on a generated video', () => {
  beforeEach(() => {
    localStorage.clear()
    addChatMedia.mockClear()
  })

  it('brings back every video setting, even when the model changes', async () => {
    const settings = useComposerSettings(catalogue())
    settings.applyDefaults()
    settings.selected.video = 'pollo/a'
    await nextTick()
    const { applyGenerationSettings } = useStudioReuse({ draft: ref(''), settings, attachments })
    const item = {
      kind: 'video',
      model: 'pollo/b',
      prompt: 'a fox',
      params: { aspect_ratio: '1:1', resolution: '1080p', duration: 8, generate_audio: false, mode: 'pro', seed: 3 },
    } as unknown as GenerationItem
    await applyGenerationSettings(item)
    await nextTick()
    expect({ ...settings.videoOpts, model: settings.selected.video }).toEqual({
      model: 'pollo/b',
      aspect_ratio: '1:1',
      resolution: '1080p',
      duration: 8,
      generate_audio: false,
      mode: 'pro',
      seed: 3,
    })
  })

  it('puts back the clip a video-to-video generation worked on', async () => {
    const settings = useComposerSettings(catalogue())
    settings.applyDefaults()
    const { applyGenerationSettings } = useStudioReuse({ draft: ref(''), settings, attachments })
    const item = {
      kind: 'video',
      model: 'pollo/a',
      conversation_id: 'c1',
      params: { source_video: 'upv_abc.mp4' },
    } as unknown as GenerationItem
    await applyGenerationSettings(item)
    expect(addChatMedia).toHaveBeenCalledWith('upv_abc.mp4', 'video', 'c1')
  })
})
