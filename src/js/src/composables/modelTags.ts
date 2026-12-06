// Capability tags (mirrors web/providers/model_tags.py TAGS, same order): the
// labels, and one colour per tag. The model picker's row badges and its filter
// menu both read these, so a tag looks the same everywhere.

export const TAG_LABELS: Readonly<Record<string, string>> = {
  img2vid: 'Image→Video',
  text2vid: 'Text→Video',
  ref2vid: 'References→Video',
  video_refs: 'Video refs (recast)',
  first_last: 'First+Last frame',
  video_edit: 'Video edit',
  video_extend: 'Video extend',
  motion: 'Motion / recast',
  lipsync: 'Lip sync',
  upscale: 'Upscale',
  bg_remove: 'Background remove',
  subtitle_remove: 'Subtitle remove',
  face_swap: 'Face swap',
  reframe: 'Reframe',
  interpolate: 'Frame interpolation',
  restyle: 'Video restyle',
  audio: 'Makes audio',
  tts: 'Text→Speech',
  music: 'Music',
  stt: 'Speech→Text',
  text2img: 'Text→Image',
  image_edit: 'Image edit',
  tools: 'Image tools',
  vision: 'Vision',
  functions: 'Tools / functions',
}

// Short forms for a model's row in the picker, where a dozen full labels would not fit on a line
const TAG_SHORT: Readonly<Record<string, string>> = {
  img2vid: 'Img→Vid',
  text2vid: 'Txt→Vid',
  ref2vid: 'Refs→Vid',
  video_refs: 'Vid refs',
  first_last: 'First+Last',
  video_edit: 'Vid edit',
  video_extend: 'Extend',
  motion: 'Motion',
  lipsync: 'Lip sync',
  bg_remove: 'BG remove',
  subtitle_remove: 'Sub remove',
  interpolate: 'Interpolate',
  restyle: 'Restyle',
  audio: 'Audio',
  tts: 'TTS',
  stt: 'STT',
  text2img: 'Txt→Img',
  image_edit: 'Edit',
  tools: 'Img tools',
  functions: 'Tools',
}

/** A tag's short form for a model's row (its full label where that is already short). */
export const tagShort = (slug: string): string => TAG_SHORT[slug] ?? tagLabel(slug)

/** A tag's label, or the slug itself for one this build doesn't know. */
export const tagLabel = (slug: string): string => TAG_LABELS[slug] ?? slug

// Hues step by the golden angle, so every tag lands well away from the ones
// before it; lightness alternates to pull neighbours further apart.
const GOLDEN_ANGLE = 137.508
const HUE_STEPS = 360
const SLUGS = Object.keys(TAG_LABELS)

export function tagColor(slug: string): string {
  const i = Math.max(0, SLUGS.indexOf(slug))
  return `hsl(${String(Math.round((i * GOLDEN_ANGLE) % HUE_STEPS))} 72% ${i % 2 ? '72' : '62'}%)`
}

export const PROVIDER_IDS = ['pollo', 'venice', 'openrouter'] as const
export type Provider = (typeof PROVIDER_IDS)[number]

// One pastel per provider, defined once in style.css (--p-*) so the picker
// tags, the filter chips and the usage cards all agree.
export const PROVIDER_COLOR: Readonly<Record<Provider, string>> = {
  pollo: 'var(--p-pollo)',
  venice: 'var(--p-venice)',
  openrouter: 'var(--p-openrouter)',
}

// Providers: Pollo ("pollo/…", billed in Pollo credits), Venice ("venice/…",
// billed to the Venice account) and OpenRouter (everything else).
export const ALL_PROVIDERS: Readonly<Record<Provider, { label: string; title: string }>> = {
  pollo: { label: 'Pollo', title: 'Runs on your Pollo account (billed in Pollo credits)' },
  venice: { label: 'Venice', title: 'Runs on your Venice account (billed in Venice credit)' },
  openrouter: { label: 'OpenRouter', title: 'Runs on OpenRouter (billed in OpenRouter credits)' },
}

export const providerOf = (id: string | null | undefined): Provider => {
  const prefix = (id ?? '').split('/')[0]
  return prefix === 'pollo' || prefix === 'venice' ? prefix : 'openrouter'
}
