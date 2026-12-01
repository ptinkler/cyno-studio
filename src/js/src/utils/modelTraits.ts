import { isTextModel } from '../composables/chatModelsApi'
import type { Model } from '../composables/chatModelsApi'
import { tagColor, tagLabel } from '../composables/modelTags'

// What the filter menu can narrow models by beyond their capability tags: uncensored (a capability, like Vision)
// and Venice's privacy levels (a group of their own). They're filtered like tags, by these slugs.
export const UNCENSORED_SLUG = 'uncensored'
export const PRIVACY_SLUGS = ['private', 'anonymized'] as const
/** "Hide free models": kept with the ticked tags, but it takes models out rather than asking for a trait. */
export const HIDE_FREE_SLUG = 'hide_free'

const TRAITS: Readonly<Record<string, { label: string; color: string }>> = {
  [UNCENSORED_SLUG]: { label: 'Uncensored', color: '#ff8a6e' },
  private: { label: 'Private', color: '#4fd1a5' },
  anonymized: { label: 'Anonymized', color: '#9aa3b2' },
  [HIDE_FREE_SLUG]: { label: 'No free', color: '#9aa3b2' },
}

export const isPrivacySlug = (slug: string): boolean => (PRIVACY_SLUGS as readonly string[]).includes(slug)

/** A model's tags plus its traits: everything the filter menu can match. */
export function traitsOf(m: Model): string[] {
  return [...m.tags, ...(m.uncensored ? [UNCENSORED_SLUG] : []), ...(m.privacy ? [m.privacy] : [])]
}

export const facetLabel = (slug: string): string => TRAITS[slug]?.label ?? tagLabel(slug)
export const facetColor = (slug: string): string => TRAITS[slug]?.color ?? tagColor(slug)

/** What a model costs, to sort by: a chat model's input + output per token, else its price per item; null if unknown
 * (a router's "depends" counts as unknown). */
export function priceOf(m: Model): number | null {
  if (!isTextModel(m)) return m.price?.usd ?? null
  // OpenRouter gives its routers -1: the price depends on the model they pick, so it isn't known
  const parts = [m.prompt_price, m.completion_price].filter((p): p is number => typeof p === 'number' && p >= 0)
  return parts.length ? parts.reduce((a, b) => a + b, 0) : null
}

/** The list's order: as it comes, or by price or name, each either way. */
/** Costs nothing: a price of 0 (OpenRouter's ":free" models). */
export const isFree = (m: Model): boolean => priceOf(m) === 0

export type SortBy = 'default' | 'price' | 'name'
export type ModelSort = 'default' | `${'price' | 'name'}-${'asc' | 'desc'}`
export const MODEL_SORTS: readonly ModelSort[] = ['default', 'price-asc', 'price-desc', 'name-asc', 'name-desc']

export const sortBy = (sort: ModelSort): SortBy =>
  sort === 'default' ? 'default' : sort.startsWith('price') ? 'price' : 'name'
export const descending = (sort: ModelSort): boolean => sort.endsWith('-desc')

/** Picking an order: a new one starts ascending; picking the one in use again flips it. */
export function nextSort(current: ModelSort, by: SortBy): ModelSort {
  if (by === 'default') return 'default'
  if (sortBy(current) !== by) return `${by}-asc`
  return descending(current) ? `${by}-asc` : `${by}-desc`
}

// The name people read, without the provider in front ("Venice: GLM" sorts under G)
const plainName = (m: Model): string => m.name.replace(/^[^:]+:\s*/, '').toLowerCase()

function byPrice(a: Model, b: Model, sign: number): number {
  const pa = priceOf(a)
  const pb = priceOf(b)
  if (pa === null || pb === null) return pa === pb ? 0 : pa === null ? 1 : -1 // unknown prices last, either way
  return sign * (pa - pb)
}

/** The models in the given order; 'default' leaves them as they are. */
export function sortModels<T extends Model>(models: readonly T[], sort: ModelSort): T[] {
  if (sort === 'default') return [...models]
  const sign = descending(sort) ? -1 : 1
  return [...models].sort((a, b) =>
    sortBy(sort) === 'price' ? byPrice(a, b, sign) : sign * plainName(a).localeCompare(plainName(b)),
  )
}
