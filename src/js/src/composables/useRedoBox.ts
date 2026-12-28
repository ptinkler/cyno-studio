import { withoutAuto } from './composerOptions'
import { ref } from 'vue'
import type { MediaCard } from './chatConversationsApi'
import type { ImageModel, VideoModel } from './chatModelsApi'
import type { Catalogues } from './useComposerSettings'
import type { RedoChoice, RedoChoices, RegenerateRequest } from './studioTypes'
import { videoImageLimit } from './useStudioAttachments'
import { cardRefFiles } from '../utils/cardSpecs'

// The box ↻ opens: one prompt, applied to this picture alone, two ways (a switch at its top, pictures only).
// New version re-runs the words (pre-filled) with the pictures the card was made from (take any away or add
// more) at a shape, size and length you can change. Change this one sends the picture itself back as the
// reference with a description of the change, so it starts with no other pictures and keeps its shape.
interface PromptSide {
  text: string
  /** Pictures it began with, to tell whether they were changed. */
  start: string[]
  refs: string[]
}
interface PromptState extends PromptSide {
  mediaId: string
  edit: boolean
  /** The shape, size and length to remake it at, and what the card was made with. */
  opts: RedoChoice
  startOpts: RedoChoice
  /** What the other side of the switch held, so flipping back loses nothing. */
  stash: PromptSide | null
}
export function useRedoBox(chatModels: Catalogues, regenerate: (request: RegenerateRequest) => void) {
  const promptBox = ref<PromptState | null>(null)
  function sideFor(item: MediaCard, edit: boolean): PromptSide {
    const start = edit ? [] : cardRefFiles(item.params)
    return { text: edit ? '' : (item.prompt ?? ''), start, refs: [...start] }
  }
  function openPrompt(item: MediaCard): void {
    const opts = madeWith(item)
    promptBox.value = {
      mediaId: item.id,
      edit: false,
      ...sideFor(item, false),
      opts: { ...opts },
      startOpts: opts,
      stash: null,
    }
  }
  function switchSide(item: MediaCard, edit: boolean): void {
    const box = promptBox.value
    if (!box || box.edit === edit) return
    const here: PromptSide = { text: box.text, start: box.start, refs: box.refs }
    Object.assign(box, { edit, ...(box.stash ?? sideFor(item, edit)), stash: here })
  }
  // Only a finished picture can be changed (a video or audio is only made again)
  const canChange = (item: MediaCard): boolean => item.kind === 'image' && !!item.file
  // What the card was made with ('' where the model's default was used)
  function madeWith(item: MediaCard): RedoChoice {
    const p = item.params ?? {}
    const text = (v: unknown): string => (typeof v === 'string' ? v : '')
    return {
      aspect_ratio: withoutAuto([text(p['aspect_ratio'])])[0] ?? '',
      resolution: text(p['resolution']),
      duration: typeof p['duration'] === 'number' ? p['duration'] : '',
    }
  }
  // The card's model, from the catalogue
  function cardModel(item: MediaCard): ImageModel | VideoModel | undefined {
    return item.kind === 'video'
      ? chatModels.video.find(m => m.id === item.model)
      : chatModels.image.find(m => m.id === item.model)
  }
  // What the card's model offers to remake it at
  function choicesFor(item: MediaCard): RedoChoices {
    const info = cardModel(item)
    if (!info) return { ratios: [], resolutions: [], durations: [] }
    return {
      ratios: withoutAuto(info.aspect_ratios),
      resolutions: info.resolutions ?? [],
      durations: 'durations' in info ? (info.durations ?? []) : [],
    }
  }
  // Only what was changed is sent: the rest stays as the card had it
  function changedOpts(box: PromptState): Partial<RegenerateRequest> {
    const out: Partial<RegenerateRequest> = {}
    if (box.opts.aspect_ratio && box.opts.aspect_ratio !== box.startOpts.aspect_ratio)
      out.aspect_ratio = box.opts.aspect_ratio
    if (box.opts.resolution && box.opts.resolution !== box.startOpts.resolution) out.resolution = box.opts.resolution
    if (box.opts.duration !== '' && box.opts.duration !== box.startOpts.duration) out.duration = box.opts.duration
    return out
  }
  // How many pictures the card's model takes (a video model's own limits; images take the usual most)
  function refLimit(item: MediaCard): number | undefined {
    if (item.kind !== 'video') return undefined
    return videoImageLimit(chatModels.video.find(m => m.id === item.model))
  }
  const sameFiles = (a: readonly string[], b: readonly string[]): boolean =>
    a.length === b.length && a.every((file, i) => file === b[i])
  function submitPrompt(item: MediaCard): void {
    const box = promptBox.value
    if (!box?.text.trim()) return
    promptBox.value = null
    // Pictures are sent only when they differ from what the card already had
    const changed = box.edit ? box.refs.length > 0 : !sameFiles(box.refs, box.start)
    regenerate({
      mediaId: item.id,
      model: item.model ?? null,
      prompt: box.text.trim(),
      edit: box.edit,
      ...(changed ? { refs: box.refs } : {}),
      ...changedOpts(box),
    })
  }
  return { promptBox, openPrompt, switchSide, canChange, choicesFor, refLimit, submitPrompt }
}
