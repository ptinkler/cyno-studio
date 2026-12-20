import type { ShowToast } from './useToast'
import { messageOf } from '../utils/errors'
import { deleteCharacter } from './charactersApi'
import type { ImageModel } from './chatModelsApi'
import { confirmDialog } from './useDialog'

/** Ask, then delete the character and its images; true once it is gone (a failure is shown as a toast). */
export async function confirmDeleteCharacter(
  character: { id: number; name: string },
  showToast: ShowToast,
): Promise<boolean> {
  const confirmed = await confirmDialog({
    title: `Delete “${character.name}”?`,
    message: 'Its images are deleted too.',
    confirmLabel: 'Delete',
    danger: true,
  })
  if (!confirmed) return false
  try {
    await deleteCharacter(character.id)
    return true
  } catch (e) {
    showToast(`Delete failed: ${messageOf(e)}`, 'error')
    return false
  }
}

// Characters need a model that takes reference images (their whole point is
// keeping a look consistent). Mirrors the server's checks: _characters_usable
// in web/chat/turn.py.

/** A chat image model (catalogue entry) that can use characters. */
export const chatImageModelTakesCharacters = (
  info: Pick<ImageModel, 'conversational' | 'input_modalities'> | null | undefined,
): boolean => !!info && (info.conversational || info.input_modalities.includes('image'))
