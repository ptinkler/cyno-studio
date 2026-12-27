/** When an attached picture sets a video's shape: only as a first frame, on a model that takes no ratio with one. */
import { describe, it, expect, vi } from 'vitest'
import { nextTick, reactive, ref } from 'vue'
import { useComposerSettings } from '../composables/useComposerSettings'
import { useStudioAttachments } from '../composables/useStudioAttachments'
import type { VideoModel } from '../composables/chatModelsApi'
import { attachment, videoModel } from './models'

const refs = { types: ['image', 'video'], limits: {}, max: 5 }
const follows = { ratio_from_image: true, frame_images: ['first_frame'] }

async function shapeFor(model: Partial<VideoModel>, files: Parameters<typeof attachment>[0][], prompt = 'go') {
  localStorage.clear()
  const settings = useComposerSettings(
    reactive({ text: [], image: [], audio: [], video: [videoModel({ id: 'v', ...model })] }),
  )
  settings.selected.video = 'v'
  settings.mode.value = 'video'
  const { attachments } = useStudioAttachments({
    active: ref('c1'),
    settings,
    draft: ref(prompt),
    showToast: vi.fn(),
    ensureConversation: () => Promise.resolve('c1'),
  })
  attachments.value = files.map(f => attachment(f))
  await nextTick()
  return settings.shapeFromImage.value
}

describe('shapeFromImage', () => {
  it('is on for a first frame', async () => {
    expect(await shapeFor(follows, [{}])).toBe(true)
    expect(await shapeFor({ ...follows, ref_mode: refs }, [{}])).toBe(true)
  })

  it('is off with no picture, or a model that takes a ratio with one', async () => {
    expect(await shapeFor(follows, [])).toBe(false)
    expect(await shapeFor({ frame_images: ['first_frame'] }, [{}])).toBe(false)
  })

  it('is off when the pictures are references', async () => {
    const model = { ...follows, ref_mode: refs }
    expect(await shapeFor(model, [{}], 'like [@image1]')).toBe(false)
    expect(await shapeFor(model, [{}, { key: 'clip', video: true }])).toBe(false)
    expect(await shapeFor({ ...follows, ref_mode: { ...refs, images_as_refs: true } }, [{}])).toBe(false)
  })
})
