import { computed } from 'vue'
import type { Ref } from 'vue'
import { characterImageUrl } from './charactersApi'
import type { Character } from './charactersApi'
import type { Attachment, LibrarySource } from './useChatAttachments'
import { MAX_ATTACHMENTS } from './useChatAttachments'
import type { ComposerSettings } from './useComposerSettings'
import type { ShowToast } from './useToast'
import { writeMentions } from '../utils/characterMentions'
import { attType } from '../utils/refItems'

interface CharacterMentionHooks {
  settings: Pick<ComposerSettings, 'mode' | 'imageInfo'>
  characters: Ref<Character[]>
  attachments: Ref<Attachment[]>
  room: () => number
  addFromLibrary: (items: readonly LibrarySource[]) => void
  showToast: ShowToast
}

// Image mode's @: a character picked there brings their pictures along, and the sent prompt says which are whose
export function useCharacterMentions({
  settings,
  characters,
  attachments,
  room,
  addFromLibrary,
  showToast,
}: CharacterMentionHooks) {
  /** How many pictures a prompt can point at: the image model's limit, 0 outside Image mode. */
  const mentionableImages = computed(() => {
    const info = settings.mode.value === 'image' ? settings.imageInfo.value : undefined
    if (!info || info.tool || !info.input_modalities.includes('image')) return 0
    return info.max_refs ?? MAX_ATTACHMENTS
  })

  const pictures = (): Attachment[] => attachments.value.filter(a => attType(a) === 'image')

  /** Attach a character's pictures, main one first, as many as fit; those already attached are left as they are. */
  function attachCharacter(id: number): void {
    const character = characters.value.find(c => c.id === id)
    if (!character || pictures().some(a => a.characters.includes(id))) return
    const free = Math.min(room(), mentionableImages.value - pictures().length)
    if (free < 1) {
      showToast(`No room for ${character.name}'s pictures: only the name is sent. Remove some to fit them.`, 'error')
      return
    }
    addFromLibrary(
      character.images.slice(0, free).map(file => ({
        id: `char:${String(id)}/${file}`,
        kind: 'image',
        thumb_url: characterImageUrl(id, file),
      })),
    )
  }

  /** The draft in the words that are sent, for the attachments that go with it. */
  const written = (text: string, sent: readonly Attachment[]): string =>
    writeMentions(
      text,
      characters.value,
      settings.mode.value === 'image'
        ? sent.filter(a => attType(a) === 'image').slice(0, mentionableImages.value)
        : null,
    )

  return { mentionableImages, attachCharacter, written }
}
