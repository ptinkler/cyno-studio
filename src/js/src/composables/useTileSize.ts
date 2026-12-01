import { ref } from 'vue'
import { readText, writeText } from '../utils/storage'

// S/M/L picture tiles: one setting for the Media page, thread galleries and Favourites, remembered in this browser.
export type TileSize = 's' | 'm' | 'l'
export const TILE_SIZES: readonly TileSize[] = ['s', 'm', 'l']
/** The narrowest a column of each size gets (the grid fills the width with as many as fit). */
export const TILE_PX: Readonly<Record<TileSize, number>> = { s: 100, m: 150, l: 230 }
const KEY = 'studio.gallerySize'

const isSize = (value: string | null): value is TileSize => value === 's' || value === 'm' || value === 'l'
const stored = readText(KEY)
const size = ref<TileSize>(isSize(stored) ? stored : 'm')

export function useTileSize() {
  function setSize(next: TileSize): void {
    size.value = next
    writeText(KEY, next)
  }
  return { size, setSize }
}
