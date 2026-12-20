import { asRecord, readStored } from '../utils/storage'

// What the chat composer remembers in this browser, and the shapes its option objects have.

export type Mode = 'auto' | 'text' | 'image' | 'video' | 'audio'

export const MODES: readonly { id: Mode; label: string }[] = [
  { id: 'auto', label: 'Auto' },
  { id: 'image', label: 'Image' },
  { id: 'video', label: 'Video' },
  { id: 'audio', label: 'Audio' },
]

export const isMode = (value: unknown): value is Mode => MODES.some(m => m.id === value)

// --- The option objects ----------------------------------------------------------------------------------------
// Each is described once, by field and kind of value; its type and its reader of stored (untrusted) JSON follow.

interface Kinds {
  text: string
  flag: boolean
  amount: number | null
  /** A number once picked, '' while left on auto. */
  length: string | number
}

type Shape = Record<string, keyof Kinds>
type ValuesOf<S extends Shape> = { -readonly [K in keyof S]: Kinds[S[K]] }

const CHECKS: { [K in keyof Kinds]: (value: unknown) => boolean } = {
  text: value => typeof value === 'string',
  flag: value => typeof value === 'boolean',
  amount: value => value === null || typeof value === 'number',
  length: value => typeof value === 'string' || typeof value === 'number',
}

/** The fields of `raw` that have the kind of value `shape` says; anything else is left out. */
function readShape<S extends Shape>(shape: S, raw: unknown): Partial<ValuesOf<S>> {
  const source = asRecord(raw)
  const out: Record<string, unknown> = {}
  for (const [field, kind] of Object.entries(shape)) {
    if (CHECKS[kind](source[field])) out[field] = source[field]
  }
  // Every value in `out` passed the check for its field's kind
  return out as Partial<ValuesOf<S>>
}

// '' = let the chat model choose (Auto), else the media model's default
const IMAGE_SHAPE = {
  aspect_ratio: 'text',
  resolution: 'text',
  azimuth: 'amount',
  elevation: 'amount',
  zoom: 'amount',
  quality: 'text',
  mode: 'text',
  seed: 'amount',
} as const
const VIDEO_SHAPE = {
  aspect_ratio: 'text',
  resolution: 'text',
  duration: 'length',
  generate_audio: 'flag',
  mode: 'text',
  seed: 'amount',
} as const
const AUDIO_SHAPE = {
  voice: 'text',
  speed: 'amount',
  volume: 'amount',
  pitch: 'amount',
  instrumental: 'flag',
  vocal_gender: 'text',
  style: 'text',
  title: 'text',
  negative_prompt: 'text',
  duration: 'length',
} as const

export type ImageOpts = ValuesOf<typeof IMAGE_SHAPE>
export type VideoOpts = ValuesOf<typeof VIDEO_SHAPE>
export type AudioOpts = ValuesOf<typeof AUDIO_SHAPE>

const defaultImageOpts = (): ImageOpts => ({
  aspect_ratio: '',
  resolution: '',
  azimuth: null,
  elevation: null,
  zoom: null,
  quality: '',
  mode: '',
  seed: null,
})
export const defaultVideoOpts = (): VideoOpts => ({
  aspect_ratio: '',
  resolution: '',
  duration: '',
  generate_audio: true,
  mode: '',
  seed: null,
})
export const defaultAudioOpts = (): AudioOpts => ({
  voice: '',
  speed: null,
  volume: null,
  pitch: null,
  instrumental: false,
  vocal_gender: '',
  style: '',
  title: '',
  negative_prompt: '',
  duration: '',
})

// Just the well-formed fields of some stored options, for laying over what the composer already has
export const partialImageOpts = (raw: unknown): Partial<ImageOpts> => readShape(IMAGE_SHAPE, raw)
export const partialVideoOpts = (raw: unknown): Partial<VideoOpts> => readShape(VIDEO_SHAPE, raw)
export const partialAudioOpts = (raw: unknown): Partial<AudioOpts> => readShape(AUDIO_SHAPE, raw)

// Stored options laid over the defaults, so a missing or odd field never leaves a hole
export const imageOptsFrom = (raw: unknown): ImageOpts => ({ ...defaultImageOpts(), ...readShape(IMAGE_SHAPE, raw) })
export const videoOptsFrom = (raw: unknown): VideoOpts => ({ ...defaultVideoOpts(), ...readShape(VIDEO_SHAPE, raw) })
export const audioOptsFrom = (raw: unknown): AudioOpts => ({ ...defaultAudioOpts(), ...readShape(AUDIO_SHAPE, raw) })

// --- The remembered picks --------------------------------------------------------------------------------------

export type PickKind = 'text' | 'image' | 'video' | 'audio'

interface Prefs {
  /** The model last picked per kind; a kind is absent until one was picked ('' is a deliberate "None"). */
  models: Partial<Record<PickKind, string>>
  mode: Mode
  imageOpts: ImageOpts
  videoOpts: VideoOpts
  audioOpts: AudioOpts
}

export const PREFS_KEY = 'chat.prefs'

/** The model last picked per kind; a kind that was never picked, or holds something else, is left out. */
function readModels(stored: Record<string, unknown>): Prefs['models'] {
  const models: Prefs['models'] = {}
  for (const kind of ['text', 'image', 'video', 'audio'] as const) {
    const pick = stored[kind]
    if (typeof pick === 'string') models[kind] = pick
  }
  return models
}

export function loadPrefs(): Prefs {
  const stored = asRecord(readStored(PREFS_KEY))
  return {
    models: readModels(stored),
    mode: isMode(stored['mode']) ? stored['mode'] : 'auto',
    imageOpts: imageOptsFrom(stored['imageOpts']),
    videoOpts: videoOptsFrom(stored['videoOpts']),
    audioOpts: audioOptsFrom(stored['audioOpts']),
  }
}
