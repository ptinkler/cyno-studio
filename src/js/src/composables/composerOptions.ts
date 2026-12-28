import type { components } from '../api/schema'
import type { AudioModel, ImageModel, VideoModel } from './chatModelsApi'
import type { AudioOpts, ImageOpts, VideoOpts } from './composerPrefs'

// Pure rules for the composer's media options: which ratios and lengths to offer, and how the options become
// the settings a turn is sent with.

type Schemas = components['schemas']

const DEFAULT_RATIOS: readonly string[] = ['1:1', '16:9', '9:16', '4:3', '3:4', '3:2', '2:3', '21:9']

// "auto"/"adaptive" are dropped from the list: the "Ratio: auto" placeholder
// already stands for them (the backend sends the model's own auto value when
// the ratio is left unset), so showing them again is a confusing duplicate.
const AUTO_RATIOS: readonly string[] = ['auto', 'adaptive']

/** A model's ratios without its "auto" ones: the unset choice stands for those. */
export const withoutAuto = (ratios: readonly string[] | null | undefined): string[] =>
  (ratios ?? []).filter(r => !AUTO_RATIOS.includes(r))

/** The aspect ratios to offer for a model: its own, else a standard set, without the "auto" ones. */
export function ratiosOf(info: { aspect_ratios?: readonly string[] | null } | undefined): string[] {
  return withoutAuto(info?.aspect_ratios?.length ? info.aspect_ratios : DEFAULT_RATIOS)
}

interface PickedOptions {
  aspect_ratio: string
  resolution: string
  duration?: string | number
}

/** A newly picked model may not offer the old picks — fall back to auto/default. */
export function dropUnsupported(
  opts: PickedOptions,
  ratios: readonly string[],
  resolutions: readonly string[],
  durations: readonly number[] | null = null,
): void {
  if (isUnsupported(opts.aspect_ratio, ratios)) opts.aspect_ratio = ''
  if (isUnsupported(opts.resolution, resolutions)) opts.resolution = ''
  if (durations && isUnsupported(opts.duration, durations)) opts.duration = ''
}

/** Drop a mode the model doesn't offer; a style (Pollo's list, loaded later) is kept only while the model stays. */
export function dropUnsupportedMode(
  opts: { mode: string },
  info: Pick<VideoModel, 'modes' | 'styles'>,
  modelChanged: boolean,
): void {
  if (info.styles ? modelChanged : isUnsupported(opts.mode, info.modes ?? [])) opts.mode = ''
}

/** An image model's quality and mode picks it doesn't offer go back to its default. */
export function dropUnsupportedImagePicks(
  opts: { quality: string; mode: string },
  info: Pick<ImageModel, 'qualities' | 'modes'>,
): void {
  if (isUnsupported(opts.quality, info.qualities ?? [])) opts.quality = ''
  if (isUnsupported(opts.mode, info.modes ?? [])) opts.mode = ''
}

/** A pick was made (not auto) and the model doesn't offer it. */
const isUnsupported = (pick: string | number | undefined, offered: readonly (string | number)[]): boolean =>
  !!pick && !offered.map(String).includes(String(pick))

// --- Audio ---------------------------------------------------------------------------------------------------

type AudioSettings = Schemas['AudioOptions']

const toNumber = (value: number | string | null): number | null =>
  value === null || value === '' ? null : Number(value)
const toText = (value: string): string | null => value.trim() || null

/** Each audio option's value as the server wants it: '' and blanks become null. */
function cleaned(opts: AudioOpts) {
  return {
    voice: opts.voice || null,
    speed: toNumber(opts.speed),
    volume: toNumber(opts.volume),
    pitch: toNumber(opts.pitch),
    instrumental: opts.instrumental,
    vocal_gender: opts.instrumental ? null : opts.vocal_gender || null,
    style: toText(opts.style),
    title: toText(opts.title),
    negative_prompt: toText(opts.negative_prompt),
    duration: toNumber(opts.duration),
  } satisfies Record<keyof AudioOpts, unknown>
}

// Which of the model's own options offers each field
const OFFERED_BY: Record<keyof AudioOpts, string> = {
  voice: 'voice',
  speed: 'tuning',
  volume: 'tuning',
  pitch: 'tuning',
  instrumental: 'instrumental',
  vocal_gender: 'instrumental',
  style: 'lyrics',
  title: 'lyrics',
  negative_prompt: 'instrumental',
  duration: 'duration',
}

/** Only what the picked audio model takes goes out (the rest stays the model's default). */
export function audioSettings(info: Pick<AudioModel, 'options'> | undefined, opts: AudioOpts): AudioSettings {
  const clean = cleaned(opts)
  const keep = <K extends keyof AudioOpts>(field: K): ReturnType<typeof cleaned>[K] | null =>
    info?.options.includes(OFFERED_BY[field]) ? clean[field] : null
  return {
    voice: keep('voice'),
    speed: keep('speed'),
    volume: keep('volume'),
    pitch: keep('pitch'),
    instrumental: keep('instrumental'),
    vocal_gender: keep('vocal_gender'),
    style: keep('style'),
    title: keep('title'),
    negative_prompt: keep('negative_prompt'),
    duration: keep('duration'),
  }
}

// --- Video ---------------------------------------------------------------------------------------------------

/**
 * `duration` '' = Auto: the attached clip's length (reference-to-video), else the model's default. The flag
 * rides along so reusing this generation's settings later lands back on Auto, not on the number Auto resolved to.
 */
export function videoSettings(
  info: Pick<VideoModel, 'generate_audio' | 'seed'> | undefined,
  opts: VideoOpts,
  clipDuration: number | null,
): Schemas['VideoTurnOptions'] {
  const takes: Partial<Pick<VideoModel, 'generate_audio' | 'seed'>> = info ?? {}
  return {
    aspect_ratio: orNull(opts.aspect_ratio),
    resolution: orNull(opts.resolution),
    duration: opts.duration ? Number(opts.duration) : clipDuration,
    duration_auto: !opts.duration,
    generate_audio: only(takes.generate_audio, opts.generate_audio),
    mode: orNull(opts.mode),
    seed: only(takes.seed, opts.seed),
  }
}

/** A text pick, or null when left on the default ('') */
const orNull = (value: string): string | null => value || null

/** `value` when the model takes it, else null */
const only = <T>(takes: boolean | null | undefined, value: T): T | null => (takes ? value : null)

// --- Image ---------------------------------------------------------------------------------------------------

type ImageTakes = Pick<ImageModel, 'tool' | 'seed' | 'qualities' | 'modes'>

/**
 * An image turn's settings; the camera move goes only to Pollo's Camera Angle tool, quality, mode and seed only to
 * a model that takes them (unset: the model's default, a random seed).
 */
export function imageSettings(info: ImageTakes | undefined, opts: ImageOpts): Schemas['ImageTurnOptions'] {
  const takes: Partial<ImageTakes> = info ?? {}
  const camera = takes.tool === 'camera'
  return {
    aspect_ratio: orNull(opts.aspect_ratio),
    resolution: orNull(opts.resolution),
    azimuth: only(camera, opts.azimuth),
    elevation: only(camera, opts.elevation),
    zoom: only(camera, opts.zoom),
    quality: only(!!takes.qualities?.length, orNull(opts.quality)),
    mode: only(!!takes.modes?.length, orNull(opts.mode)),
    seed: only(takes.seed, opts.seed),
  }
}
