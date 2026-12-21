import { computed, reactive, ref, watch } from 'vue'
import type { Ref } from 'vue'
import type { Character } from './charactersApi'
import type { Mode } from './composerPrefs'
import type { ComposerSettings } from './useComposerSettings'
import { patchConversation } from './chatConversationsApi'
import { fetchCharacters } from './charactersApi'
import type { ShowToast } from './useToast'
import { messageOf } from '../utils/errors'

// Replace the item with the same id in a list, or add it
export function upsert<T extends { id: unknown }>(list: T[], item: T): void {
  const i = list.findIndex(x => x.id === item.id)
  if (i === -1) list.push(item)
  else list.splice(i, 1, item)
}

/** A picture to start a new character from: a file already in a chat, or one not uploaded yet (a video's frame). */
export type CharacterSeed =
  | { kind: 'chat'; conversationId: string; file: string; preview: string }
  | { kind: 'file'; file: File; preview: string }

// Only the chat model sees the characters (Auto, and words-only redos). Image, Video and Audio mode send just what
// is written and attached (mirrors TurnBase in web/chat/turn_base.py).
function characterBlocker(mode: Mode): string | null {
  return mode === 'auto' || mode === 'text' ? null : 'Characters are used in Auto. Here only what you attach is sent.'
}

interface CharacterHooks {
  convId: Ref<string | null>
  /** The composer settings: the mode decides whether characters are used. */
  settings: Pick<ComposerSettings, 'mode'>
  ensureConversation: () => Promise<string>
  showToast: ShowToast
}

// Characters for the open chat: every saved one plus the chat's own (ad
// hoc) ones, which are attached, and the editor's state.
export function useChatCharacters({ convId, settings, ensureConversation, showToast }: CharacterHooks) {
  const characters = ref<Character[]>([])
  const characterIds = ref<number[]>([]) // attached to this chat itself (or the next new one)
  const charEditor = reactive<{
    open: boolean
    character: Character | null
    conversationId: string | null
    seed: readonly CharacterSeed[]
  }>({ open: false, character: null, conversationId: null, seed: [] })
  const attachedCharacters = computed(() =>
    [...new Set(characterIds.value)].flatMap(id => characters.value.find(c => c.id === id) ?? []),
  )
  const characterNames = computed(() => attachedCharacters.value.map(c => c.name).join(', '))
  // When they can't be used, attached characters stay attached but unused
  const characterSupport = computed(() => {
    const reason = characterBlocker(settings.mode.value)
    return reason ? { ok: false, reason } : { ok: true, reason: null }
  })

  // A chat's own (ad hoc) characters only come back when asked for by chat id,
  // so reload when the open chat changes (a refresh opens it after the first load)
  let loadSeq = 0
  async function loadCharacters(): Promise<void> {
    const seq = ++loadSeq
    try {
      const list = await fetchCharacters({ conversationId: convId.value })
      if (seq === loadSeq) characters.value = list
    } catch {
      /* 401 handled by auth prompt */
    }
  }
  watch(convId, loadCharacters)

  async function setCharacters(ids: number[]): Promise<void> {
    characterIds.value = ids
    if (!convId.value) return // new chats get them on creation
    try {
      await patchConversation(convId.value, { character_ids: ids })
    } catch (e) {
      showToast(`Couldn't update characters: ${messageOf(e)}`, 'error')
    }
  }

  function editCharacter(character: Character): void {
    Object.assign(charEditor, { open: true, character, conversationId: null, seed: [] })
  }

  // Characters made in a chat belong to it (ad hoc) until saved
  async function newCharacter(seed: readonly CharacterSeed[] = []): Promise<void> {
    let id: string
    try {
      id = await ensureConversation()
    } catch (e) {
      showToast(messageOf(e), 'error')
      return
    }
    Object.assign(charEditor, { open: true, character: null, conversationId: id, seed })
  }

  // The chat model used (or made) some: they're attached now
  function onCharacterSaved(saved: Character): void {
    upsert(characters.value, saved)
    if (charEditor.character?.id === saved.id) charEditor.character = saved
    // Made here: the server attached it to this chat
    if (saved.conversation_id === convId.value && !characterIds.value.includes(saved.id)) {
      characterIds.value = [...characterIds.value, saved.id]
    }
  }

  function onCharacterDeleted(id: number): void {
    characters.value = characters.value.filter(c => c.id !== id)
    characterIds.value = characterIds.value.filter(x => x !== id) // the server detaches it too
  }

  return {
    characters,
    characterIds,
    charEditor,
    attachedCharacters,
    characterNames,
    characterSupport,
    loadCharacters,
    setCharacters,
    editCharacter,
    newCharacter,
    onCharacterSaved,
    onCharacterDeleted,
  }
}
