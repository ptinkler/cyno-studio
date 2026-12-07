import { computed } from 'vue'
import type { Ref } from 'vue'
import type { LibraryEntry } from './mediaApi'

/** ← → in a viewer opened from a grid: step to the tile before / after the open one, in the order the grid shows; the
 * last one asks for the next page first. */
export function useViewerStep(grid: {
  items: Ref<readonly LibraryEntry[]>
  hasMore: Ref<boolean>
  loadMore: () => Promise<void>
  open: () => LibraryEntry | null
  show: (entry: LibraryEntry) => void
}) {
  const at = computed(() => grid.items.value.findIndex(i => i.id === grid.open()?.id))
  const canPrev = computed(() => at.value > 0)
  const canNext = computed(() => at.value !== -1 && (at.value < grid.items.value.length - 1 || grid.hasMore.value))

  async function step(by: 1 | -1): Promise<void> {
    const from = grid.open()?.id
    if (by === 1 && at.value === grid.items.value.length - 1) await grid.loadMore()
    if (grid.open()?.id !== from) return // closed, or moved on, while the page came
    const next = grid.items.value[at.value + by]
    if (next) grid.show(next)
  }
  return { canPrev, canNext, step }
}
