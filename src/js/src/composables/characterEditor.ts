import type { Character, Look } from './charactersApi'
import {
  addLook,
  characterImageUrl,
  copyChatImageToCharacter,
  createCharacter,
  deleteLook,
  updateCharacter,
  updateLook,
  uploadCharacterImage,
} from './charactersApi'
import { importMediaToCharacter } from './mediaApi'
import type { CharacterSeed } from './useChatCharacters'

// What the character editor holds while it is open, and how that is saved.

export const MAX_IMAGES = 6 // mirrors MAX_IMAGES in web/characters.py

/** An image in the editor, main first: one already saved, or one to add when the character is saved. */
export type EditorImage =
  | { kind: 'saved'; saved: string; preview: string; key: string }
  | { kind: 'media'; mediaId: string; preview: string; key: string }
  | (CharacterSeed & { key: string })
type NewImage = Exclude<EditorImage, { kind: 'saved' }>

/** A look in the editor; `id` is null until it is saved. */
export interface EditorLook {
  key: string
  id: string | null
  name: string
  images: EditorImage[]
}

export const newKey = (): string => Math.random().toString(36).slice(2)

export const editorLook = (character: Character, look: Look): EditorLook => ({
  key: look.id,
  id: look.id,
  name: look.name,
  images: look.images.map(saved => ({
    kind: 'saved',
    saved,
    preview: characterImageUrl(character.id, saved),
    key: saved,
  })),
})

function addImage(id: number, look: string, img: NewImage): Promise<Character> {
  switch (img.kind) {
    case 'chat':
      return copyChatImageToCharacter(id, look, img.conversationId, img.file)
    case 'media':
      return importMediaToCharacter(img.mediaId, id, look)
    case 'file':
      return uploadCharacterImage(id, look, img.file)
  }
}

const imagesOf = (character: Character, look: string): string[] =>
  character.looks.find(k => k.id === look)?.images ?? []

/** Add a look's new pictures and put them all in the order shown. */
async function saveImages(start: Character, id: string, images: readonly EditorImage[]): Promise<Character> {
  let character = start
  const order: string[] = []
  for (const img of images) {
    if (img.kind === 'saved') {
      order.push(img.saved)
      continue
    }
    const before = new Set(imagesOf(character, id))
    character = await addImage(character.id, id, img)
    order.push(...imagesOf(character, id).filter(file => !before.has(file))) // none: it already has this picture
  }
  return order.join('/') === imagesOf(character, id).join('/')
    ? character
    : updateLook(character.id, id, { images: order })
}

/** Save one look: made if it is new, renamed, and its removed pictures dropped before new ones go in. */
async function saveLook(start: Character, look: EditorLook, id: string): Promise<Character> {
  const stored = start.looks.find(k => k.id === id)
  const kept = look.images.flatMap(img => (img.kind === 'saved' ? img.saved : []))
  const same = stored?.name === look.name && stored.images.every(file => kept.includes(file))
  const character = same ? start : await updateLook(start.id, id, { name: look.name, images: kept })
  return saveImages(character, id, look.images)
}

export interface EditorForm {
  name: string
  description: string
  looks: readonly EditorLook[]
  /** The key of the chosen look. */
  chosen: string
}

/** Save every look, in order; the character, and the id each look was saved under (by its key). */
async function saveLooks(
  start: Character,
  looks: readonly EditorLook[],
  unclaimed: string[],
): Promise<{ character: Character; ids: Map<string, string> }> {
  let character = start
  const ids = new Map<string, string>()
  for (const look of looks) {
    let id = look.id ?? unclaimed.shift()
    if (id === undefined) {
      character = await addLook(character.id, look.name)
      id = character.looks.at(-1)?.id ?? ''
    }
    ids.set(look.key, id)
    character = await saveLook(character, look, id)
  }
  return { character, ids }
}

/** Delete the looks taken out of the form: only ones it had, as another may have been made meanwhile. */
async function deleteRemoved(start: Character, had: readonly Look[], kept: ReadonlySet<string>): Promise<Character> {
  let character = start
  for (const gone of had.filter(k => !kept.has(k.id))) character = await deleteLook(character.id, gone.id)
  return character
}

/** Save the whole form over `existing` (null: a new character, in this chat only when `conversationId` is given). */
export async function saveCharacter(
  existing: Character | null,
  form: EditorForm,
  conversationId: string | null,
): Promise<Character> {
  const fields = { name: form.name.trim(), description: form.description.trim() }
  const start = existing
    ? await updateCharacter(existing.id, fields)
    : await createCharacter({ ...fields, conversation_id: conversationId })
  // A new character comes with one empty look: the form's first
  const saved = await saveLooks(start, form.looks, existing ? [] : start.looks.map(k => k.id))
  const character = await deleteRemoved(saved.character, existing?.looks ?? [], new Set(saved.ids.values()))
  const chosen = saved.ids.get(form.chosen)
  return chosen === undefined || chosen === character.look_id
    ? character
    : updateCharacter(character.id, { look_id: chosen })
}
