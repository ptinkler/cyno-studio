import type { Character, Look } from '../composables/charactersApi'
import type { RefItem } from './refItems'

// Characters in a prompt: a look is [@c<character>_<look>] in the draft (a pill in the prompt box), written out in
// plain words when it is sent.

/** A picture that goes with the prompt, and the looks it shows (by their name in the draft). */
interface SentPicture {
  looks: readonly string[]
}

/** "Mira", or "Mira / Winter coat" when there are several looks to tell apart. */
export const lookLabel = (character: Pick<Character, 'name' | 'looks'>, look: Look): string =>
  character.looks.length > 1 ? `${character.name} / ${look.name}` : character.name

/** What a look is called in the draft. */
export const mentionOf = (characterId: number, lookId: string): string => `c${String(characterId)}_${lookId}`

/** The character and look a draft name stands for (undefined when either has gone). */
export function mentioned(
  characters: readonly Character[],
  name: string,
): { character: Character; look: Look } | undefined {
  const [, id, lookId] = /^c(\d+)_(\w+)$/.exec(name) ?? []
  const character = characters.find(c => String(c.id) === id)
  const look = character?.looks.find(k => k.id === lookId)
  return character && look && { character, look }
}

/** A character's looks as things to mention, the chosen one first. */
export function lookItems(character: Character, pictureUrl: (characterId: number, file: string) => string): RefItem[] {
  const chosenFirst = [...character.looks].sort(
    (a, b) => Number(b.id === character.look_id) - Number(a.id === character.look_id),
  )
  return chosenFirst.map(look => {
    const name = mentionOf(character.id, look.id)
    const [main] = look.images
    return {
      key: name,
      name,
      label: lookLabel(character, look),
      type: 'character',
      preview: main === undefined ? null : pictureUrl(character.id, main),
    }
  })
}

/**
 * The prompt as it is sent: a character by name, with the number of their picture the first time ("Mira (image 2)").
 * `pictures` are the ones the model gets, in order; null when it can't be pointed at them, and only names are written.
 * With `tags` a picture keeps its tag, which the video models read: "Mira [@image2]".
 */
export function writeMentions(
  text: string,
  characters: readonly Character[],
  pictures: readonly SentPicture[] | null,
  tags = false,
): string {
  const introduced = new Set<string>()
  const named = text.replace(/\[@(c\d+_\w+)\]/g, (tag, name: string) => {
    const found = mentioned(characters, name)
    if (!found) return tag
    const at = (pictures ?? []).findIndex(p => p.looks.includes(name))
    if (at === -1 || introduced.has(name)) return found.character.name
    introduced.add(name)
    const n = String(at + 1)
    return `${found.character.name} ${tags ? `[@image${n}]` : `(image ${n})`}`
  })
  return pictures && !tags ? named.replace(/\[@image(\d+)\]/g, 'image $1') : named
}
