import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import MediaPlayer from '../components/MediaPlayer.vue'
import FrameActions from '../components/studio/FrameActions.vue'
import { readVolume } from '../utils/mediaVolume'
import type { Wrapper } from './dom'

const KEY = 'studio.mediaVolume'

const mediaOf = (w: Wrapper): HTMLMediaElement => {
  const el = w.find('video, audio').element
  if (!(el instanceof HTMLMediaElement)) throw new Error('no media element')
  return el
}

const press = (w: Wrapper, key: string): Promise<void> => w.find('media-controller').trigger('keydown', { key })

beforeEach(() => {
  localStorage.clear()
})

it('starts its controls on a page without an error', async () => {
  const failed = vi.fn()
  process.on('uncaughtException', failed)
  process.on('unhandledRejection', failed)
  const w = mount(MediaPlayer, { props: { src: '/a.mp4' }, attachTo: document.body })
  await new Promise(resolve => setTimeout(resolve, 50)) // the controls look for the video a moment after they mount
  w.unmount()
  process.off('uncaughtException', failed)
  process.off('unhandledRejection', failed)
  expect(failed).not.toHaveBeenCalled()
})

describe('volume memory', () => {
  it('starts full and unmuted when nothing is stored', () => {
    expect(readVolume()).toEqual({ volume: 1, muted: false })
  })

  it('ignores junk and clamps what was stored', () => {
    localStorage.setItem(KEY, JSON.stringify({ volume: 7, muted: 'yes' }))
    expect(readVolume()).toEqual({ volume: 1, muted: false })
    localStorage.setItem(KEY, 'not json')
    expect(readVolume()).toEqual({ volume: 1, muted: false })
  })

  it('starts every player at the last volume set on any of them', async () => {
    const first = mount(MediaPlayer, { props: { src: '/a.mp4' } })
    const el = mediaOf(first)
    el.volume = 0.3
    el.muted = true
    el.dispatchEvent(new Event('volumechange'))
    expect(JSON.parse(localStorage.getItem(KEY) ?? '{}')).toEqual({ volume: 0.3, muted: true })

    const second = mount(MediaPlayer, { props: { src: '/b.mp3', kind: 'audio' } })
    await nextTick()
    expect(mediaOf(second).volume).toBe(0.3)
    expect(mediaOf(second).muted).toBe(true)
  })

  it('stops saving once the player is gone', () => {
    const w = mount(MediaPlayer, { props: { src: '/a.mp4' } })
    const el = mediaOf(w)
    w.unmount()
    el.volume = 0.1
    el.dispatchEvent(new Event('volumechange'))
    expect(localStorage.getItem(KEY)).toBeNull()
  })
})

describe('MediaPlayer', () => {
  it('loops when asked, and L or the loop button flips it', async () => {
    const w = mount(MediaPlayer, { props: { src: '/a.mp4', loop: true } })
    expect(mediaOf(w).loop).toBe(true)
    await press(w, 'l')
    expect(w.emitted('update:loop')).toEqual([[false]])
    await w.find('button[aria-label="Loop"]').trigger('click')
    expect(w.emitted('update:loop')?.[1]).toEqual([true])
  })

  it('steps one frame with , and . (and pauses)', async () => {
    const w = mount(MediaPlayer, { props: { src: '/a.mp4' } })
    const el = mediaOf(w)
    Object.defineProperty(el, 'duration', { value: 5 })
    el.currentTime = 1
    await press(w, '.')
    expect(el.currentTime).toBeCloseTo(1 + 1 / 24)
    await press(w, ',')
    await press(w, ',')
    expect(el.currentTime).toBeCloseTo(1 - 1 / 24)
  })

  it('M mutes', async () => {
    const w = mount(MediaPlayer, { props: { src: '/a.mp4' } })
    await press(w, 'm')
    expect(mediaOf(w).muted).toBe(true)
  })

  it('has no frame stepping or frame saving for sound', () => {
    const w = mount(MediaPlayer, { props: { src: '/a.mp3', kind: 'audio', frames: true } })
    expect(w.find('button[aria-label="Back one frame"]').exists()).toBe(false)
    expect(w.find('button[aria-label="Save this frame"]').exists()).toBe(false)
  })

  it('offers saving a frame only where asked', () => {
    expect(
      mount(MediaPlayer, { props: { src: '/a.mp4' } })
        .find('[aria-label="Save this frame"]')
        .exists(),
    ).toBe(false)
    expect(
      mount(MediaPlayer, { props: { src: '/a.mp4', frames: true } })
        .find('[aria-label="Save this frame"]')
        .exists(),
    ).toBe(true)
  })
})

describe('FrameActions', () => {
  const frame = new File(['x'], 'frame-1_00s.png', { type: 'image/png' })

  beforeEach(() => {
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:frame')
  })
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('sends the frame to Edit, Animate, Chat or a new character', async () => {
    const w = mount(FrameActions, { props: { frame } })
    const buttons = w.findAll('.fa-grid button')
    for (const b of buttons) await b.trigger('click')
    expect(w.emitted('use')).toEqual([
      [{ frame, mode: 'image' }],
      [{ frame, mode: 'video' }],
      [{ frame, mode: 'auto' }],
      [{ frame, mode: 'character' }],
    ])
  })

  it('downloads it under its own name', () => {
    const w = mount(FrameActions, { props: { frame } })
    expect(w.find('a[aria-label="Download frame"]').attributes('download')).toBe('frame-1_00s.png')
  })
})
