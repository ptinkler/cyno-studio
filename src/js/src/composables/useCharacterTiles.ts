import { ref } from 'vue'
import { characterImageUrl, fetchCharacters } from './charactersApi'
import type { LibraryEntry } from './mediaApi'
import { lookLabel } from '../utils/characterMentions'

// The picker's Characters: every picture of the characters this chat can use, as tiles picked like any other.
// Their id is the character's own reference ("char:<id>/<file>"), which attaching copies into the chat.
export function useCharacterTiles(chat: () => string | null) {
  const tiles = ref<LibraryEntry[]>([])
  const loading = ref(false)

  async function load(): Promise<void> {
    loading.value = true
    try {
      const characters = await fetchCharacters({ conversationId: chat() })
      tiles.value = characters.flatMap(c =>
        c.looks.flatMap(look =>
          look.images.map((file, n): LibraryEntry => ({
            id: `char:${String(c.id)}/${file}`,
            kind: 'image',
            source: 'upload',
            origin: 'library',
            name: `${lookLabel(c, look)}${look.images.length > 1 ? ` ${String(n + 1)}` : ''}`,
            url: characterImageUrl(c.id, file),
            thumb_url: characterImageUrl(c.id, file),
            created_at: null,
            duration: null,
          })),
        ),
      )
    } catch {
      tiles.value = []
    } finally {
      loading.value = false
    }
  }

  return { tiles, loading, load }
}
