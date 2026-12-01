import type { LibraryEntry } from './mediaApi'

// The media library (see web/media/): the API wrappers are typed in mediaApi.ts and re-exported here.
export {
  fetchMedia,
  fetchMediaPage,
  uploadMedia,
  deleteMediaMany,
  downloadMediaMany,
  deleteMedia,
  fetchBlockedCounts,
  clearBlocked,
  importMediaToChat,
  importMediaToCharacter,
} from './mediaApi'

const hasTitle = (title: string | null | undefined): title is string =>
  title !== null && title !== undefined && title !== ''

/** Where an item came from, for display. */
export function mediaOrigin(item: Pick<LibraryEntry, 'origin' | 'conversation_title'>): string {
  const title = item.conversation_title
  if (item.origin === 'chat') return hasTitle(title) ? title : 'Chat'
  if (item.origin === 'orphan') return hasTitle(title) ? `${title} (orphaned)` : 'Orphaned'
  return 'Library'
}
