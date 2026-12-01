import type { LibraryEntry } from '../composables/mediaApi'

const hasTitle = (title: string | null | undefined): title is string =>
  title !== null && title !== undefined && title !== ''

/** Where an item came from, for display. */
export function mediaOrigin(item: Pick<LibraryEntry, 'origin' | 'conversation_title'>): string {
  const title = item.conversation_title
  if (item.origin === 'chat') return hasTitle(title) ? title : 'Chat'
  if (item.origin === 'orphan') return hasTitle(title) ? `${title} (orphaned)` : 'Orphaned'
  return 'Library'
}
