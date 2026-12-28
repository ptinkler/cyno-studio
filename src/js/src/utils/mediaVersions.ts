import type { MediaCard } from '../composables/chatConversationsApi'

// A card's versions as the server counts them (web/chat/slots.py all_versions): the other versions in order, with
// the live one at `version_shown` (when it has finished: a picture, or a failed attempt). Hidden ones are skipped
// by the arrows unless the user asked to see them.

interface VersionEntry {
  /** Its place among them all (what the server's version and hide routes take). */
  index: number
  hidden: boolean
  failed: boolean
}

const liveFinished = (item: MediaCard): boolean => !!item.file || item.status === 'error'

/** Where the live version sits among them all. */
export const shownIndex = (item: MediaCard): number => item.version_shown ?? (item.versions ?? []).length

export function versionEntries(item: MediaCard): VersionEntry[] {
  const others = (item.versions ?? []).map(v => ({ hidden: !!v.hidden, failed: v.status === 'error' }))
  const at = Math.min(shownIndex(item), others.length)
  const live = liveFinished(item) ? [{ hidden: !!item.hidden, failed: item.status === 'error' }] : []
  return [...others.slice(0, at), ...live, ...others.slice(at)].map((v, index) => ({ ...v, index }))
}

export interface Try {
  /** Its place among the versions (what picking it sends). */
  index: number
  /** The card as it is with this version showing. */
  card: MediaCard
  /** The one the chat uses for now. */
  live: boolean
}

/** One reply's tries at a picture, to see side by side until one is picked (empty: there is nothing to pick). */
export function triesOf(item: MediaCard): Try[] {
  const from = item.tries_from
  if (from == null || item.status === 'error') return []
  const at = shownIndex(item)
  const others = [...(item.versions ?? [])]
  const all = [
    ...others.slice(0, at).map(v => ({ ...item, ...v })),
    item,
    ...others.slice(at).map(v => ({ ...item, ...v })),
  ]
  const tries = all.map((card, index) => ({ index, card, live: index === at })).slice(from)
  const seen = tries.filter(t => t.live || !!t.card.file)
  return seen.length > 1 ? seen : []
}

/** The versions the arrows step through: the hidden ones only when asked, and always the one showing. */
export function steps(item: MediaCard, showHidden: boolean): number[] {
  const here = shownIndex(item)
  return versionEntries(item)
    .filter(v => showHidden || !v.hidden || v.index === here)
    .map(v => v.index)
}

/** The version one step before (-1) or after (1) the one showing, or null at either end. */
export function stepFrom(item: MediaCard, by: number, showHidden: boolean): number | null {
  const list = steps(item, showHidden)
  const at = list.indexOf(shownIndex(item))
  return list[at + by] ?? null
}

/** The nearest version still to see once the one showing is hidden: the one before, else the one after. */
export function afterHiding(item: MediaCard): number | null {
  const here = shownIndex(item)
  const left = versionEntries(item).filter(v => !v.hidden && v.index !== here)
  return [...left].reverse().find(v => v.index < here)?.index ?? left.find(v => v.index > here)?.index ?? null
}

export const hiddenCount = (item: MediaCard): number => versionEntries(item).filter(v => v.hidden).length

/** The wording something was made from, when it isn't the one its prompt has now (null: it is, or unknown). */
export function earlierWording(
  made: number | null | undefined,
  now: number | null | undefined,
  history: readonly string[],
): string | null {
  if (made == null || now == null || made === now) return null
  return history[made] ?? ''
}
