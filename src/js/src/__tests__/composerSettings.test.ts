import { describe, it, expect, beforeEach } from 'vitest'
import { nextTick, reactive } from 'vue'
import { useComposerSettings } from '../composables/useComposerSettings'
import type { Catalogues } from '../composables/useComposerSettings'
import { audioModel, composerSettings, conversation, imageModel, textModel, videoModel } from './models'

const STORE_KEY = 'chat.prefs'

// A catalogue in the shape /api/chat/models returns
const catalogue = () =>
  reactive<Catalogues>({
    text: [textModel({ id: 'anthropic/claude-sonnet', supports_tools: true }), textModel({ id: 'openai/gpt-5' })],
    image: [imageModel({ id: 'pollo/seedream' }), imageModel({ id: 'pollo/flux2max' })],
    video: [videoModel({ id: 'pollo/seedance20fast' })],
    audio: [audioModel({ id: 'pollo/elevenv3' })],
  })

describe('useComposerSettings: remembered models that no longer exist', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('replaces a renamed or retired pick with a default', () => {
    // what this browser remembered before the Pollo keys lost their v1 suffix
    localStorage.setItem(STORE_KEY, JSON.stringify({ image: 'pollo/seedreamv1', video: 'pollo/seedance20fastv1' }))
    const s = useComposerSettings(catalogue())
    s.applyDefaults()
    expect(s.selected.image).toBe('pollo/seedream')
    expect(s.selected.video).toBe('pollo/seedance20fast')
  })

  it('keeps a remembered pick the catalogue still has', () => {
    localStorage.setItem(STORE_KEY, JSON.stringify({ image: 'pollo/flux2max' }))
    const s = useComposerSettings(catalogue())
    s.applyDefaults()
    expect(s.selected.image).toBe('pollo/flux2max')
  })

  it('keeps a deliberate "None" for image and video', () => {
    localStorage.setItem(STORE_KEY, JSON.stringify({ image: '', video: '' }))
    const s = useComposerSettings(catalogue())
    s.applyDefaults()
    expect(s.selected.image).toBe('')
    expect(s.selected.video).toBe('')
  })

  it("does not discard a pick while that provider's catalogue is empty", () => {
    // A provider outage (or no key yet) must not wipe what the user chose
    localStorage.setItem(STORE_KEY, JSON.stringify({ image: 'pollo/seedream' }))
    const models = catalogue()
    models.image = []
    const s = useComposerSettings(models)
    s.applyDefaults()
    expect(s.selected.image).toBe('pollo/seedream')
  })

  it('ignores a thread model the catalogue no longer has, keeping the current pick', () => {
    const s = useComposerSettings(catalogue())
    s.applyDefaults()
    const before = s.selected.image
    s.applyChat(conversation({ image_model: 'pollo/polloimage2', settings: null }))
    expect(s.selected.image).toBe(before)
  })

  it('adopts a thread model the catalogue has', () => {
    const s = useComposerSettings(catalogue())
    s.applyChat(
      conversation({ image_model: 'pollo/flux2max', settings: composerSettings({ audio_model: 'pollo/elevenv3' }) }),
    )
    expect(s.selected.image).toBe('pollo/flux2max')
    expect(s.selected.audio).toBe('pollo/elevenv3')
  })
})

describe('useComposerSettings: a video that takes the shape of its picture', () => {
  it('offers and sends no ratio while that is so, and keeps the pick for after', () => {
    localStorage.clear()
    const s = useComposerSettings(catalogue())
    s.applyDefaults()
    s.videoOpts.aspect_ratio = '16:9'
    s.shapeFromImage.value = true
    expect(s.videoShowsRatio.value).toBe(false)
    expect(s.turnSettings().video_options.aspect_ratio).toBeNull()
    s.shapeFromImage.value = false
    expect(s.videoShowsRatio.value).toBe(true)
    expect(s.turnSettings().video_options.aspect_ratio).toBe('16:9')
  })
})

describe('useComposerSettings: picks the model does not offer', () => {
  it('go back to the default when a chat or a reused request brings them in', async () => {
    localStorage.clear()
    const models = catalogue()
    models.video = [videoModel({ id: 'v', aspect_ratios: ['16:9', 'adaptive'], resolutions: ['480p'], durations: [5] })]
    const s = useComposerSettings(models)
    s.applyDefaults()
    await nextTick()
    Object.assign(s.videoOpts, { aspect_ratio: 'adaptive', resolution: '4k', duration: 9 })
    await nextTick()
    expect(s.videoOpts).toMatchObject({ aspect_ratio: '', resolution: '', duration: '' })
    Object.assign(s.videoOpts, { aspect_ratio: '16:9', resolution: '480p', duration: 5 })
    await nextTick()
    expect(s.videoOpts).toMatchObject({ aspect_ratio: '16:9', resolution: '480p', duration: 5 })
  })
})
