/** The composer's pure pieces: what it reads back from storage, and how its options become a turn's settings. */
import { beforeEach, describe, expect, it } from 'vitest'
import {
  audioSettings,
  dropUnsupported,
  dropUnsupportedMode,
  imageSettings,
  ratiosOf,
  videoSettings,
} from '../composables/composerOptions'
import { presetFrom, snapshotKey } from '../composables/composerPresets'
import { PREFS_KEY, defaultAudioOpts, defaultVideoOpts, loadPrefs } from '../composables/composerPrefs'

beforeEach(() => {
  localStorage.clear()
})

describe('loadPrefs', () => {
  it('is all defaults when nothing is stored', () => {
    const prefs = loadPrefs()
    expect(prefs.models).toEqual({})
    expect(prefs.mode).toBe('auto')
    expect(prefs.videoOpts).toEqual(defaultVideoOpts())
  })

  it('keeps what is well-formed and drops what is not', () => {
    localStorage.setItem(
      PREFS_KEY,
      JSON.stringify({
        text: 5,
        image: 'pollo/seedream',
        mode: 'telepathy',
        memory: 'lots',
        imageOpts: { aspect_ratio: 7, resolution: '2K', azimuth: 'left', zoom: 4 },
        videoOpts: { duration: 8, generate_audio: 'yes', extra: true },
      }),
    )
    const prefs = loadPrefs()
    expect(prefs.models).toEqual({ image: 'pollo/seedream' })
    expect(prefs.mode).toBe('auto')
    expect(prefs.imageOpts).toEqual({
      aspect_ratio: '',
      resolution: '2K',
      azimuth: null,
      elevation: null,
      zoom: 4,
      quality: '',
      mode: '',
      seed: null,
    })
    expect(prefs.videoOpts).toEqual({ ...defaultVideoOpts(), duration: 8 })
  })

  it('survives storage that is not JSON', () => {
    localStorage.setItem(PREFS_KEY, '{nope')
    expect(loadPrefs().mode).toBe('auto')
  })
})

describe('audioSettings', () => {
  const opts = {
    ...defaultAudioOpts(),
    voice: 'v1',
    speed: 1.2,
    style: '  jazz ',
    instrumental: true,
    vocal_gender: 'f',
  }

  it('sends only the options the model offers', () => {
    const got = audioSettings({ options: ['voice'] }, opts)
    expect(got.voice).toBe('v1')
    expect(got.speed).toBeNull()
    expect(got.style).toBeNull()
  })

  it('cleans blanks to null and trims text', () => {
    const got = audioSettings({ options: ['voice', 'tuning', 'lyrics', 'instrumental', 'duration'] }, opts)
    expect(got.speed).toBe(1.2)
    expect(got.volume).toBeNull()
    expect(got.style).toBe('jazz')
    expect(got.title).toBeNull()
    expect(got.duration).toBeNull()
  })

  it('drops the vocal gender of an instrumental track', () => {
    expect(audioSettings({ options: ['instrumental'] }, opts).vocal_gender).toBeNull()
    expect(audioSettings({ options: ['instrumental'] }, { ...opts, instrumental: false }).vocal_gender).toBe('f')
  })

  it('sends nothing for an unknown model', () => {
    expect(Object.values(audioSettings(undefined, opts)).every(v => v === null)).toBe(true)
  })
})

describe('imageSettings', () => {
  const opts = {
    aspect_ratio: '',
    resolution: '2x',
    azimuth: 90,
    elevation: -10,
    zoom: null,
    quality: 'high',
    mode: 'sunburst',
    seed: 7,
  }

  it('sends the camera move only to the Camera Angle tool', () => {
    expect(imageSettings({ tool: 'camera' }, opts)).toEqual({
      aspect_ratio: null,
      resolution: '2x',
      azimuth: 90,
      elevation: -10,
      zoom: null,
      quality: null,
      mode: null,
      seed: null,
    })
    expect(imageSettings({ tool: 'upscale' }, opts)).toMatchObject({ resolution: '2x', azimuth: null, elevation: null })
  })

  it('sends quality, mode and seed only to a model that takes them', () => {
    const takes = { tool: null, seed: true, qualities: ['low', 'high'], modes: ['flare', 'sunburst'] }
    expect(imageSettings(takes, opts)).toMatchObject({ quality: 'high', mode: 'sunburst', seed: 7 })
    expect(imageSettings({ ...takes, seed: false, qualities: null }, opts)).toMatchObject({
      quality: null,
      mode: 'sunburst',
      seed: null,
    })
  })
})

describe('videoSettings', () => {
  it('uses the attached clip and says Auto while the length is left unset', () => {
    const got = videoSettings({ generate_audio: true }, { ...defaultVideoOpts(), generate_audio: false }, 7)
    expect(got).toMatchObject({ duration: 7, duration_auto: true, generate_audio: false })
  })

  it('uses a picked length and does not call it Auto', () => {
    const got = videoSettings({ generate_audio: null }, { ...defaultVideoOpts(), duration: '5' }, 7)
    expect(got).toMatchObject({ duration: 5, duration_auto: false, generate_audio: null })
  })

  it('sends a picked mode, and none when it is left on the default', () => {
    expect(videoSettings(undefined, { ...defaultVideoOpts(), mode: 'pro' }, null).mode).toBe('pro')
    expect(videoSettings(undefined, defaultVideoOpts(), null).mode).toBeNull()
  })
})

describe('options a model does not offer', () => {
  it('fall back to auto when a new model lacks the old pick', () => {
    const opts = { aspect_ratio: '4:3', resolution: '1080p', duration: 10 as string | number }
    dropUnsupported(opts, ['1:1'], ['720p'], [5])
    expect(opts).toEqual({ aspect_ratio: '', resolution: '', duration: '' })
  })

  it('leave an unset option alone, and offer standard ratios without the "auto" ones', () => {
    const opts = { aspect_ratio: '', resolution: '' }
    dropUnsupported(opts, [], [])
    expect(opts).toEqual({ aspect_ratio: '', resolution: '' })
    expect(ratiosOf({ aspect_ratios: ['auto', '16:9'] })).toEqual(['16:9'])
    expect(ratiosOf(undefined)).toContain('1:1')
  })

  it('drop a mode the model lacks; keep a style unless the model changed', () => {
    const opts = { mode: 'face' }
    dropUnsupportedMode(opts, { modes: ['fast', 'pro'] }, true)
    expect(opts.mode).toBe('')
    const style = { mode: 'anime' }
    dropUnsupportedMode(style, { styles: true }, false)
    expect(style.mode).toBe('anime')
    dropUnsupportedMode(style, { styles: true }, true)
    expect(style.mode).toBe('')
  })
})

describe('presets', () => {
  it('need an id, a name and a mode; the rest is filled in', () => {
    expect(presetFrom({ name: 'x', mode: 'image' })).toBeNull()
    expect(presetFrom({ id: 'a', name: 'x', mode: 'warp' })).toBeNull()
    const preset = presetFrom({ id: 'a', name: 'x', mode: 'image', models: { image: 'm', video: 3 } })
    expect(preset?.models).toEqual({ text: '', image: 'm', video: '', audio: '' })
    expect(preset?.videoOpts).toEqual(defaultVideoOpts())
  })

  it('compare equal whatever order their options were written in', () => {
    const a = presetFrom({ id: '1', name: 'a', mode: 'video', videoOpts: { resolution: '720p', aspect_ratio: '16:9' } })
    const b = presetFrom({ id: '2', name: 'b', mode: 'video', videoOpts: { aspect_ratio: '16:9', resolution: '720p' } })
    expect(a && b && snapshotKey(a) === snapshotKey(b)).toBe(true)
  })
})
