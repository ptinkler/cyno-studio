import { ref, watch } from 'vue'
import type { Ref } from 'vue'
import type { components } from '../api/schema'
import type { Mode } from './composerPrefs'
import type { TurnSettingsBody } from './useComposerSettings'
import { enhanceChatPrompt, estimateChatCost } from './chatToolsApi'
import type { ShowToast } from './useToast'
import { messageOf } from '../utils/errors'
import { creditsToUsd } from '../utils/format'
import { providerOf } from './modelTags'

type Schemas = components['schemas']

/** Pollo's price for the current setup, in credits (with and without its discount). */
type CreditEstimate = Schemas['CreditEstimate']
/** What sending would cost now, in USD (null: the provider can't say), and where that figure comes from. */
export interface PriceEstimate {
  usd: number | null
  tip: string
}

// OpenRouter has no quote endpoint: its media cost is known only once the job has run
const NO_QUOTE: PriceEstimate = {
  usd: null,
  tip: "OpenRouter can't price a job before it runs, so there's no quote. The real cost shows on the reply once it's done.",
}

export function pricedBy(result: Schemas['Estimate']): PriceEstimate | null {
  const { estimate, usd } = result
  if (estimate) return { usd: creditsToUsd(estimate.credits), tip: polloTip(estimate) }
  return usd == null ? null : { usd, tip: "Venice's price" }
}

function polloTip(e: CreditEstimate): string {
  const credits = String(e.credits)
  return e.full_credits > e.credits
    ? `Pollo's estimate: ${credits} credits (${String(e.full_credits)} before discount)`
    : `Pollo's estimate: ${credits} credits`
}

type MediaKind = 'image' | 'video' | 'audio'

const ESTIMATE_DELAY_MS = 400

const MEDIA_MODES: readonly Mode[] = ['image', 'video', 'audio']
const isMediaMode = (mode: Mode): mode is MediaKind => MEDIA_MODES.includes(mode)

/** The chip without asking anyone: nothing for no model, the note for OpenRouter; undefined when the provider quotes. */
export function unasked(model: string): PriceEstimate | null | undefined {
  if (!model) return null
  return providerOf(model) === 'openrouter' ? NO_QUOTE : undefined
}

interface EstimateHooks {
  mode: Ref<Mode>
  selected: Record<'image' | 'video' | 'audio', string>
  turnSettings: () => TurnSettingsBody
  attachments: Ref<readonly { video: boolean; audio: boolean }[]>
  draft: Ref<string>
}

/** The inputs that price a generation of `kind`: its own options, and for speech the text. */
function priceInputs(kind: MediaKind, settings: TurnSettingsBody, draft: string): Partial<Schemas['EstimateRequest']> {
  switch (kind) {
    case 'video':
      return { ...settings.video_options }
    case 'image':
      return { ...settings.image_options }
    case 'audio':
      return { prompt: draft.trim(), audio_options: settings.audio_options }
  }
}

// The provider's own current price for what's set up in the composer (Pollo and Venice models), asked again shortly after each change;
// OpenRouter models get a note instead, since OpenRouter gives no quotes
export function useStudioEstimate({ mode, selected, turnSettings, attachments, draft }: EstimateHooks) {
  const estimate = ref<PriceEstimate | null>(null)
  let timer: ReturnType<typeof setTimeout> | undefined
  let seq = 0

  async function refresh(): Promise<void> {
    const kind = mode.value
    const mine = ++seq
    if (!isMediaMode(kind)) {
      estimate.value = null
      return
    }
    const model = selected[kind]
    const fixed = unasked(model)
    if (fixed !== undefined) {
      estimate.value = fixed
      return
    }
    try {
      const result = await estimateChatCost({
        model,
        kind,
        ...priceInputs(kind, turnSettings(), draft.value),
        n_images: attachments.value.filter(a => !a.video && !a.audio).length,
      })
      if (mine === seq) estimate.value = pricedBy(result)
    } catch {
      if (mine === seq) estimate.value = null
    }
  }

  watch(
    () =>
      JSON.stringify([
        mode.value,
        selected.image,
        selected.video,
        selected.audio,
        turnSettings(),
        attachments.value.length,
        mode.value === 'audio' ? draft.value : '',
      ]),
    () => {
      clearTimeout(timer)
      timer = setTimeout(() => void refresh(), ESTIMATE_DELAY_MS)
    },
    { immediate: true },
  )
  return estimate
}

interface EnhanceHooks {
  mode: Ref<Mode>
  selected: { text: string }
  draft: Ref<string>
  showToast: ShowToast
}

// Enhance button: rewrite the draft with the text model. Only on request —
// sending never alters the prompt.
export function useStudioEnhance({ mode, selected, draft, showToast }: EnhanceHooks) {
  const enhancing = ref(false)

  async function enhanceDraft(): Promise<void> {
    const prompt = draft.value.trim()
    if (!prompt || enhancing.value) return
    if (!selected.text) {
      showToast('Pick a text model to enhance prompts', 'error')
      return
    }
    enhancing.value = true
    try {
      const result = await enhanceChatPrompt({
        prompt,
        model: selected.text,
        kind: mode.value === 'video' ? 'video' : 'image',
      })
      draft.value = result.prompt
    } catch (e) {
      showToast(messageOf(e), 'error')
    } finally {
      enhancing.value = false
    }
  }

  return { enhancing, enhanceDraft }
}
