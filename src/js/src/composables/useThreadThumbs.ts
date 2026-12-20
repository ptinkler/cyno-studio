import { ref, watch } from 'vue'
import type { Ref } from 'vue'
import { fetchConversationThumbs } from './chatConversationsApi'
import { chatMediaPreviewUrl } from './chatFilesApi'

// Each thread's newest picture, as a small preview URL by thread id, fetched again whenever the list changes.
// Threads with no picture are left out (they show their icon instead).
export function useThreadThumbs(ids: () => readonly string[]): Ref<Record<string, string>> {
  const thumbs = ref<Record<string, string>>({})
  watch(
    () => ids().join(','),
    async joined => {
      if (!joined) return
      try {
        const found = await fetchConversationThumbs([...ids()])
        thumbs.value = Object.fromEntries(
          Object.entries(found.thumbs).map(([id, file]) => [id, chatMediaPreviewUrl(id, file)]),
        )
      } catch {
        /* the icons stay */
      }
    },
    { immediate: true },
  )
  return thumbs
}
