import type { Character } from '../composables/charactersApi'
import type { RefItem } from './refItems'

// Characters in a prompt: [@c12] in the draft (a pill in the prompt box), written out in plain words when it is sent.

/** A picture that goes with the prompt, and the characters it shows. */
interface SentPicture {
  characters: readonly number[]
}

export const characterItem = (character: Character, preview: string | null): RefItem => ({
  key: `character-${String(character.id)}`,
  name: `c${String(character.id)}`,
  label: character.name,
  type: 'character',
  preview,
})

/** "image 2", "images 1 to 3", "images 1, 3 and 4". */
function imageNumbers(numbers: readonly number[]): string {
  const [first = 0] = numbers
  const last = numbers.at(-1) ?? first
  if (numbers.length === 1) return `image ${String(first)}`
  if (numbers.length > 2 && last - first === numbers.length - 1) return `images ${String(first)} to ${String(last)}`
  return `images ${numbers.slice(0, -1).join(', ')} and ${String(last)}`
}

/**
 * The prompt as it is sent: a character by name, with the numbers of their pictures the first time ("Mira (images 1
 * to 3)"). `pictures` are the ones the image model gets, in order; null outside Image mode, where only names are written.
 */
export function writeMentions(
  text: string,
  characters: readonly Character[],
  pictures: readonly SentPicture[] | null,
): string {
  const introduced = new Set<number>()
  const named = text.replace(/\[@c(\d+)\]/g, (tag, digits: string) => {
    const id = Number(digits)
    const character = characters.find(c => c.id === id)
    if (!character) return tag
    const numbers = (pictures ?? []).flatMap((p, i) => (p.characters.includes(id) ? [i + 1] : []))
    if (!numbers.length || introduced.has(id)) return character.name
    introduced.add(id)
    return `${character.name} (${imageNumbers(numbers)})`
  })
  return pictures ? named.replace(/\[@image(\d+)\]/g, 'image $1') : named
}
