import { onMounted, onBeforeUnmount } from 'vue'

// Ctrl+V of files (a copied picture, a screenshot) to whichever drop zone was put on screen last: a picker opened
// over the character editor takes the paste, not the editor under it. A paste that holds only text is left alone.
type Taker = (files: File[]) => void
const takers: Taker[] = []

function onPaste(event: ClipboardEvent): void {
  const files = [...(event.clipboardData?.files ?? [])]
  const take = takers.at(-1)
  if (!files.length || !take) return
  event.preventDefault()
  take(files)
}

export function usePasteFiles(take: Taker): void {
  onMounted(() => {
    if (!takers.length) window.addEventListener('paste', onPaste)
    takers.push(take)
  })
  onBeforeUnmount(() => {
    takers.splice(takers.lastIndexOf(take), 1)
    if (!takers.length) window.removeEventListener('paste', onPaste)
  })
}
