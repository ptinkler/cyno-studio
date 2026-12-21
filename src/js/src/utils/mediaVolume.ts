import { asRecord, readStored, writeStored } from './storage'

// The players' volume and mute, remembered in this browser only (each device keeps its own): every player starts
// at the last level set on any of them.
const KEY = 'studio.mediaVolume'

export interface MediaVolume {
  volume: number
  muted: boolean
}

export function readVolume(): MediaVolume {
  const stored = asRecord(readStored(KEY))
  const volume = typeof stored['volume'] === 'number' ? Math.min(Math.max(stored['volume'], 0), 1) : 1
  return { volume, muted: stored['muted'] === true }
}

/** Start `el` at the remembered volume, and remember whatever is set on it from now on. Returns the unhook. */
export function rememberVolume(el: HTMLMediaElement): () => void {
  const { volume, muted } = readVolume()
  el.volume = volume
  el.muted = muted
  const save = (): void => {
    writeStored(KEY, { volume: el.volume, muted: el.muted })
  }
  el.addEventListener('volumechange', save)
  return () => {
    el.removeEventListener('volumechange', save)
  }
}
