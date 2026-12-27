import type { LibraryEntry } from '../composables/mediaApi'
import type { GenerationItem } from '../composables/studioTypes'

// What a chat made, as the library lists it (null where the library row has none)
const madeWith = (
  e: LibraryEntry,
): Pick<GenerationItem, 'prompt' | 'model' | 'cost' | 'params' | 'conversation_title' | 'chats'> => ({
  prompt: e.prompt ?? null,
  model: e.model ?? null,
  cost: e.cost ?? null,
  params: e.params ?? null,
  conversation_title: e.conversation_title ?? null,
  chats: e.chats ?? null,
})

/** A library row as the full picture viewer takes it (the same viewer galleries, Favourites and chat use). */
export function libraryToGeneration(e: LibraryEntry): GenerationItem {
  return {
    id: e.media_id ?? e.id,
    kind: e.kind,
    conversation_id: e.conversation_id ?? '',
    message_id: e.message_id ?? null,
    file: e.name,
    url: e.url,
    preview: e.thumb_url,
    created_at: e.created_at,
    favourite: e.favourite ?? null,
    orphan: e.origin === 'orphan',
    request_in_message: e.source === 'generated' && e.message_id != null,
    ...madeWith(e),
  }
}
