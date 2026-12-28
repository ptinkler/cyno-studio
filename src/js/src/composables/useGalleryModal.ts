import { ref } from 'vue'
import type { Studio } from './useStudio'
import { chatMediaPreviewUrl } from './chatFilesApi'
import type { GenerationItem, ImagePick } from './studioTypes'

// The generation shown in the big-view card modal, opened from a chat reply or the queue (with the chat's actions —
// regenerate, delete), and what the modal's buttons do. Galleries and Favourites use the media library's own viewer
// and send its actions here.
export function useGalleryModal({
  studio,
  genQueue,
  openThreadView,
  openInChat,
}: {
  studio: Pick<
    Studio,
    | 'messages'
    | 'favouriteMedia'
    | 'regenerateMedia'
    | 'applyGenerationSettings'
    | 'send'
    | 'useImage'
    | 'deleteExchange'
    | 'newCharacter'
  >
  genQueue: { refresh: () => Promise<void> }
  openThreadView: (id: string) => void
  openInChat: (id?: string) => Promise<void>
}) {
  const {
    messages,
    favouriteMedia,
    regenerateMedia,
    applyGenerationSettings,
    send,
    useImage,
    deleteExchange,
    newCharacter,
  } = studio
  const galleryItem = ref<GenerationItem | null>(null)

  const messageOf = (item: GenerationItem) => messages.value.find(m => m.id === item.message_id)

  function openGeneration(item: GenerationItem): void {
    galleryItem.value = item
  }

  /** Star or unstar through the chat, so its messages show it too. */
  async function setFavourite(item: GenerationItem, favourite: boolean): Promise<void> {
    if (item.message_id === null) return
    await favouriteMedia({ message_id: item.message_id }, { mediaId: item.id, favourite })
  }

  async function onGalleryFavourite(item: GenerationItem): Promise<void> {
    const favourite = !item.favourite
    await setFavourite(item, favourite)
    // The open modal holds a copy of the item, so flip its star too
    if (galleryItem.value?.id === item.id) galleryItem.value = { ...galleryItem.value, favourite }
  }

  // Modal "Retry" / "Regenerate". A failed item retries in place (backend only
  // allows regenerating errored media); a successful one re-rolls as a fresh
  // generation with the same settings (apply + send), leaving the original.
  async function regenerateFromModal(item: GenerationItem): Promise<void> {
    if (item.status === 'error') {
      const msg = messageOf(item)
      if (msg) void regenerateMedia(msg, { mediaId: item.id })
    } else {
      galleryItem.value = null
      await applyGenerationSettings(item)
      void send()
    }
    void genQueue.refresh()
    galleryItem.value = null
  }

  // "Use settings": fill the composer from this generation (model, mode, options,
  // prompt), close the modal, and leave it for the user to tweak and Generate.
  function useSettingsFromModal(item: GenerationItem): void {
    void applyGenerationSettings(item)
    galleryItem.value = null
  }

  // Edit / Animate / Chat: attach the image, switch mode, and close the modal. Chat goes to its thread's chat first
  // (opening a thread puts back that thread's own mode, and a gallery has no chat mode).
  async function useImageFromModal(pick: ImagePick): Promise<void> {
    galleryItem.value = null
    if (pick.mode === 'auto') await openInChat(pick.conversation_id)
    useImage(pick)
  }

  async function deleteFromModal(item: GenerationItem): Promise<void> {
    const msg = messageOf(item)
    galleryItem.value = null
    if (msg) await deleteExchange(msg)
  }

  function openThreadFromModal(convId: string): void {
    galleryItem.value = null
    openThreadView(convId)
  }

  // "Make a character from this picture": the editor starts with it as the first image
  function makeCharacterFromModal(item: GenerationItem): void {
    galleryItem.value = null
    if (!item.file) return
    void newCharacter([
      {
        kind: 'chat',
        conversationId: item.conversation_id,
        file: item.file,
        preview: chatMediaPreviewUrl(item.conversation_id, item.file),
      },
    ])
  }

  return {
    galleryItem,
    openGeneration,
    setFavourite,
    onGalleryFavourite,
    regenerateFromModal,
    useSettingsFromModal,
    useImageFromModal,
    deleteFromModal,
    openThreadFromModal,
    makeCharacterFromModal,
  }
}
