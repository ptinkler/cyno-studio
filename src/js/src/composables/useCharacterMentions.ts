import { computed } from 'vue'
import type { Ref } from 'vue'
import { lookSheetUrl } from './charactersApi'
import type { Character } from './charactersApi'
import type { VideoModel } from './chatModelsApi'
import type { Attachment, LibrarySource } from './useChatAttachments'
import { MAX_ATTACHMENTS } from './useChatAttachments'
import type { ComposerSettings } from './useComposerSettings'
import { refModeImageLimit } from './useStudioAttachments'
import type { ShowToast } from './useToast'
import { mentioned, writeMentions } from '../utils/characterMentions'
import { attType } from '../utils/refItems'

// How many pictures a video model takes as references its prompt can mention
function referencePictures(model: VideoModel | undefined): number {
  const refMode = model?.ref_mode
  return refMode && (refMode.types ?? ['image']).includes('image') ? refModeImageLimit(refMode) : 0
}

interface CharacterMentionHooks {
  settings: Pick<ComposerSettings, 'mode' | 'imageInfo' | 'videoInfo'>
  characters: Ref<Character[]>
  attachments: Ref<Attachment[]>
  room: () => number
  addFromLibrary: (items: readonly LibrarySource[]) => void
  showToast: ShowToast
}

// @ in Image and Video mode: a character picked there brings their picture along, and the sent prompt says which it is
export function useCharacterMentions({
  settings,
  characters,
  attachments,
  room,
  addFromLibrary,
  showToast,
}: CharacterMentionHooks) {
  /** How many pictures a prompt can point at: the limit of the image model, or of a video model that takes references. */
  const mentionableImages = computed(() => {
    if (settings.mode.value === 'video') return referencePictures(settings.videoInfo.value)
    const info = settings.mode.value === 'image' ? settings.imageInfo.value : undefined
    if (!info || info.tool || !info.input_modalities.includes('image')) return 0
    return info.max_refs ?? MAX_ATTACHMENTS
  })

  const pictures = (): Attachment[] => attachments.value.filter(a => attType(a) === 'image')

  /** Attach a look as one picture, the grid of its pictures; one already attached is left as it is. */
  function attachLook(name: string): void {
    const found = mentioned(characters.value, name)
    if (!found || pictures().some(a => a.looks.includes(name))) return
    const { character, look } = found
    if (Math.min(room(), mentionableImages.value - pictures().length) < 1) {
      showToast(`No room for ${character.name}'s picture: only the name is sent. Remove a picture to fit it.`, 'error')
      return
    }
    addFromLibrary([
      { id: `look:${String(character.id)}/${look.id}`, kind: 'image', thumb_url: lookSheetUrl(character.id, look) },
    ])
  }

  /** The draft in the words that are sent, for the attachments that go with it. */
  const written = (text: string, sent: readonly Attachment[]): string =>
    writeMentions(
      text,
      characters.value,
      settings.mode.value === 'image' || mentionableImages.value
        ? sent.filter(a => attType(a) === 'image').slice(0, mentionableImages.value)
        : null,
      settings.mode.value === 'video',
    )

  return { mentionableImages, attachLook, written }
}
