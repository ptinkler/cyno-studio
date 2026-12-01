import { computed } from 'vue'
import type { Ref } from 'vue'
import type { Model, ModelKind } from './chatModelsApi'
import { useModelFavourites } from './useModelFavourites'
import { useModelFilters } from './useModelFilters'
import { useShowHidden } from './useShowHidden'
import { ALL_PROVIDERS, PROVIDER_COLOR, PROVIDER_IDS, TAG_LABELS, providerOf } from './modelTags'
import {
  HIDE_FREE_SLUG,
  PRIVACY_SLUGS,
  isFree,
  UNCENSORED_SLUG,
  facetColor,
  facetLabel,
  isPrivacySlug,
  sortModels,
  traitsOf,
} from '../utils/modelTraits'
import type { Provider } from './modelTags'
import type { ModelSort } from '../utils/modelTraits'

const MAX_LISTED = 200 // models shown outside Favourites

/** The model picker's props that decide what it lists. */
export interface ModelListProps {
  models: readonly Model[]
  modelValue: string
  kind: ModelKind
}

/** A provider chip in the filter menu: how many models it has, and its colour. */
export interface ProviderFacet {
  id: Provider
  label: string
  title: string
  n: number
  color: string
}

/** A capability tag in the filter menu. */
export interface TagFacet {
  slug: string
  label: string
  n: number
  color: string
}

export interface ActiveChip {
  key: string
  label: string
  color?: string
  /** Switch this filter off. */
  off: () => void
}

export interface ModelSection {
  id: 'fav' | 'all'
  label: string
  models: Model[]
}

// What the model picker lists: the catalogue narrowed by "Show hidden", the provider, capability (with uncensored)
// and privacy facets and the search text, put in price order when asked, then split into Favourites and the rest. `props` is the picker's props (reactive);
// `query` is a ref of the search box. The current pick always stays in the list.
export function useModelList(props: ModelListProps, query: Ref<string>) {
  const { favourites, isFavourite, toggleFavourite } = useModelFavourites()
  const { showHidden } = useShowHidden()
  const { filters, toggleProvider, toggleTag, clear: clearFilters, hasActive, setSort } = useModelFilters()

  // Hidden models (not enabled for this API key, or retired) only show behind "Show hidden"
  const hiddenCount = computed(() => props.models.filter(m => m.hidden).length)
  const visibleModels = computed(() =>
    props.models.filter(m => m.id === props.modelValue || showHidden.value || !m.hidden),
  )

  // Provider facet: which providers the list spans, with counts. Chips are only
  // offered when more than one provider is present.
  const providerCounts = computed(() => {
    const counts: Partial<Record<Provider, number>> = {}
    for (const m of visibleModels.value) {
      const p = providerOf(m.id)
      counts[p] = (counts[p] ?? 0) + 1
    }
    return counts
  })
  const providersPresent = computed(() => PROVIDER_IDS.filter(id => providerCounts.value[id]))
  const showProviders = computed(() => providersPresent.value.length > 1)
  const providerFacet = computed<ProviderFacet[]>(() =>
    showProviders.value
      ? providersPresent.value.map(id => ({
          id,
          ...ALL_PROVIDERS[id],
          n: providerCounts.value[id] ?? 0,
          color: PROVIDER_COLOR[id],
        }))
      : [],
  )

  // Tag facets: the capabilities present across this kind's models (uncensored first), and the privacy levels
  const tagCounts = computed(() => {
    const counts = new Map<string, number>()
    for (const m of visibleModels.value) for (const t of traitsOf(m)) counts.set(t, (counts.get(t) ?? 0) + 1)
    return counts
  })
  const facetOf = (slugs: readonly string[]): TagFacet[] =>
    slugs
      .filter(slug => tagCounts.value.has(slug))
      .map(slug => ({ slug, label: facetLabel(slug), n: tagCounts.value.get(slug) ?? 0, color: facetColor(slug) }))
  const tagsPresent = computed(() => facetOf([UNCENSORED_SLUG, ...Object.keys(TAG_LABELS)]))
  const privacyPresent = computed(() => facetOf(PRIVACY_SLUGS))
  const freeCount = computed(() => visibleModels.value.filter(isFree).length)
  const sort = computed(() => filters[props.kind].sort)

  const selProviders = computed(() => filters[props.kind].providers)
  const selTags = computed(() => filters[props.kind].tags)
  // Something other than search/show-hidden is narrowing the list
  const anyFilter = computed(() => hasActive(props.kind))
  const hasFacets = computed(
    () =>
      providerFacet.value.length > 0 ||
      tagsPresent.value.length > 0 ||
      privacyPresent.value.length > 0 ||
      freeCount.value > 0 ||
      hiddenCount.value > 0,
  )
  const filterCount = computed(() => selProviders.value.length + selTags.value.length)
  const activeChips = computed<ActiveChip[]>(() => [
    ...selProviders.value.map(id => ({
      key: `p-${id}`,
      label: ALL_PROVIDERS[id].label,
      color: PROVIDER_COLOR[id],
      off: () => {
        toggleProvider(props.kind, id)
      },
    })),
    ...selTags.value.map(slug => ({
      key: `t-${slug}`,
      label: facetLabel(slug),
      color: facetColor(slug),
      off: () => {
        toggleTag(props.kind, slug)
      },
    })),
  ])

  // Facets AND together (provider ∧ capability ∧ privacy ∧ price). A model needs every capability ticked (Vision and
  // Tools means both), one of the providers ticked, one of the privacy levels ticked, and not to be free when
  // free ones are hidden. The current pick always passes.
  const selCaps = computed(() => selTags.value.filter(t => !isPrivacySlug(t) && t !== HIDE_FREE_SLUG))
  const hideFree = computed(() => selTags.value.includes(HIDE_FREE_SLUG))
  const selPrivacy = computed(() => selTags.value.filter(isPrivacySlug))
  const providerOk = (m: Model): boolean => !selProviders.value.length || selProviders.value.includes(providerOf(m.id))
  function traitsOk(m: Model): boolean {
    const traits = traitsOf(m)
    if (!selCaps.value.every(t => traits.includes(t))) return false
    return !selPrivacy.value.length || selPrivacy.value.some(t => traits.includes(t))
  }
  const passesFilters = (m: Model): boolean =>
    m.id === props.modelValue || (providerOk(m) && !(hideFree.value && isFree(m)) && traitsOk(m))
  const searched = computed(() => {
    const faceted = visibleModels.value.filter(passesFilters)
    const q = query.value.trim().toLowerCase()
    const found = q ? faceted.filter(m => m.id.toLowerCase().includes(q) || m.name.toLowerCase().includes(q)) : faceted
    return sortModels(found, sort.value)
  })

  // Favourites keep the order they were starred in (unless sorted); models that have left the catalogue
  // are skipped rather than shown broken
  const favouriteModels = computed(() => {
    const byId = new Map(searched.value.map(m => [m.id, m]))
    return sortModels(
      favourites[props.kind].flatMap(id => byId.get(id) ?? []),
      sort.value,
    )
  })
  const otherModels = computed(() => searched.value.filter(m => !isFavourite(props.kind, m.id)).slice(0, MAX_LISTED))
  const filtered = computed(() => [...favouriteModels.value, ...otherModels.value])
  const sections = computed<ModelSection[]>(() => {
    const out: ModelSection[] = []
    if (favouriteModels.value.length) out.push({ id: 'fav', label: '★ Favourites', models: favouriteModels.value })
    // Only label the main list when there's a favourites list to tell it apart from
    out.push({ id: 'all', label: favouriteModels.value.length ? 'All models' : '', models: otherModels.value })
    return out
  })

  function clearAll(): void {
    clearFilters(props.kind)
  }

  return {
    showHidden,
    visibleModels,
    hiddenCount,
    privacyPresent,
    freeCount,
    sort,
    setSort: (to: ModelSort) => {
      setSort(props.kind, to)
    },
    showProviders,
    providerFacet,
    tagsPresent,
    selProviders,
    selTags,
    anyFilter,
    hasFacets,
    filterCount,
    activeChips,
    filtered,
    sections,
    isFavourite,
    toggleFavourite,
    toggleProvider,
    toggleTag,
    clearAll,
  }
}
