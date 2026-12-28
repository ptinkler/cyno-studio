import type { components } from '../api/schema'
import { api } from './useApi'

// Characters (see web/characters.py): a name, description and a few reference images, attachable to chats
// and generations. Ad-hoc ones belong to the chat they were made in until promoted to saved.
type Schemas = components['schemas']

export type Character = Schemas['CharacterInfo']
export type ListedCharacter = Schemas['ListedCharacter']

const enc = encodeURIComponent
const id = (value: number): string => String(value)

export const fetchCharacters = async ({
  conversationId = null,
  includeAdhoc = false,
}: { conversationId?: string | null; includeAdhoc?: boolean } = {}) => {
  const params = new URLSearchParams()
  if (conversationId) params.set('conversation_id', conversationId)
  if (includeAdhoc) params.set('include_adhoc', 'true')
  const qs = params.toString()
  const { characters } = await (qs ? api.get(`/api/characters?${qs}`) : api.get('/api/characters'))
  return characters
}
export const createCharacter = (data: Schemas['CharacterIn']) => api.post('/api/characters', data)
export const updateCharacter = (characterId: number, data: Schemas['CharacterUpdate']) =>
  api.patch(`/api/characters/${id(characterId)}`, data)
export const deleteCharacter = (characterId: number) => api.delete(`/api/characters/${id(characterId)}`)
export const promoteCharacter = (characterId: number) => api.post(`/api/characters/${id(characterId)}/promote`)
export const uploadCharacterImage = (characterId: number, look: string, file: Blob) =>
  api.upload(`/api/characters/${id(characterId)}/images?look=${enc(look)}`, file)
export const copyChatImageToCharacter = (characterId: number, look: string, conversationId: string, file: string) =>
  api.post(`/api/characters/${id(characterId)}/images/from-chat`, { conversation_id: conversationId, file, look })

// Looks: each a name and its own pictures, one of them chosen (web/character_looks.py)
export type Look = Schemas['LookInfo']
export const addLook = (characterId: number, name: string) =>
  api.post(`/api/characters/${id(characterId)}/looks`, { name })
export const updateLook = (characterId: number, look: string, data: Schemas['LookUpdate']) =>
  api.patch(`/api/characters/${id(characterId)}/looks/${enc(look)}`, data)
export const deleteLook = (characterId: number, look: string) =>
  api.delete(`/api/characters/${id(characterId)}/looks/${enc(look)}`)
/** Have an image model make a look from the chosen one; it is saved and chosen. */
export const makeLook = (characterId: number, data: Schemas['MakeLook']) =>
  api.post(`/api/characters/${id(characterId)}/looks/make`, data)
/** A look's pictures as the one grid an image model gets (the pictures' names keep it fresh). */
export const lookSheetUrl = (characterId: number, look: Look) =>
  `/api/characters/${id(characterId)}/looks/${enc(look.id)}/sheet?v=${enc(look.images.join())}`

export const characterImageUrl = (characterId: number, file: string) =>
  `/api/characters/${id(characterId)}/images/${enc(file)}`
/** The character's main (first) image, or null. */
export const characterAvatar = (character: Pick<Character, 'id' | 'images'> | null | undefined) => {
  const [main] = character?.images ?? []
  return character && main !== undefined ? characterImageUrl(character.id, main) : null
}
