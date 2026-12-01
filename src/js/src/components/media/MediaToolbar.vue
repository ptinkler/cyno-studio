<script setup lang="ts">
import { computed } from 'vue'
import { vTip } from '../../directives/tip'
import FilterRow from '../studio/FilterRow.vue'
import FilterPopover from '../studio/FilterPopover.vue'
import SortMenu from '../SortMenu.vue'
import { useModelName } from '../../composables/useModelName'
import { NEWEST, filtersSet, restingQuery } from '../../composables/useMediaBrowser'
import type { MediaQuery, MediaTab } from '../../composables/useMediaBrowser'
import type { SortOption } from '../../utils/sortOptions'

// The media library's toolbar, on the Media page and in the media picker: search, order, ☆ favourites only, and
// one Filter popover. Buttons a place adds (select all, upload) go in the slot, after the rest.
const props = defineProps<{
  tab: MediaTab
  /** The models and chats the library holds, for the Model and Chat filters. */
  choices: { models: readonly string[]; chats: readonly { id: string; title: string }[] }
  /** What this place fixes, so it isn't offered: a gallery's chat, Favourites' ☆. */
  locked?: readonly (keyof MediaQuery)[] | undefined
}>()
const query = defineModel<MediaQuery>('query', { required: true })
const open = (field: keyof MediaQuery): boolean => !props.locked?.includes(field)
const modelName = useModelName()

interface Choice {
  id: string
  label: string
}
const SOURCES: readonly Choice[] = [
  { id: 'all', label: 'Any' },
  { id: 'generated', label: 'Generated' },
  { id: 'upload', label: 'Uploaded' },
]
const ORIGINS: readonly Choice[] = [
  { id: 'all', label: 'Anywhere' },
  { id: 'chat', label: 'Chats' },
  { id: 'library', label: 'Library' },
  { id: 'orphan', label: 'Orphaned' },
]
const WHEN: readonly Choice[] = [
  { id: 'all', label: 'Any time' },
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Past week' },
  { id: 'month', label: 'Past month' },
  { id: 'older', label: 'Older' },
]
const PROVIDERS: readonly Choice[] = [
  { id: 'all', label: 'Any' },
  { id: 'venice', label: 'Venice' },
  { id: 'openrouter', label: 'OpenRouter' },
  { id: 'pollo', label: 'Pollo' },
]
const COSTS: readonly Choice[] = [
  { id: 'all', label: 'Any' },
  { id: 'free', label: 'Free / unknown' },
  { id: 'low', label: 'Under $0.05' },
  { id: 'mid', label: '$0.05 – $0.50' },
  { id: 'high', label: 'Over $0.50' },
]
const SHAPES: readonly Choice[] = [
  { id: 'all', label: 'Any' },
  { id: 'portrait', label: 'Portrait' },
  { id: 'square', label: 'Square' },
  { id: 'landscape', label: 'Landscape' },
]
const LENGTHS: readonly Choice[] = [
  { id: 'all', label: 'Any' },
  { id: 'short', label: 'Up to 5s' },
  { id: 'medium', label: '6–10s' },
  { id: 'long', label: 'Over 10s' },
]
// ⇅: newest first until picked otherwise; each order starts the way most wanted (longest, priciest, A–Z).
// Length is a video's only.
const DATE: SortOption = { by: 'date', label: 'Date', first: 'desc', words: ['oldest first', 'newest first'] }
const LENGTH: SortOption = { by: 'length', label: 'Length', first: 'desc', words: ['shortest first', 'longest first'] }
const COST: SortOption = { by: 'cost', label: 'Cost', first: 'desc', words: ['cheapest first', 'priciest first'] }
const NAME: SortOption = { by: 'name', label: 'Name', words: ['A–Z', 'Z–A'] }
const sorts = computed<SortOption[]>(() => (props.tab === 'video' ? [DATE, LENGTH, COST, NAME] : [DATE, COST, NAME]))

const active = computed(() => filtersSet(query.value))
function clear(): void {
  const { q, sort, favsOnly } = query.value
  Object.assign(query.value, restingQuery(), { q, sort, favsOnly })
}
// The rows, each a select over its choices: [label, field, choices, shown]
const rows = computed(() =>
  (
    [
      ['Source', 'source', SOURCES, true],
      ['From', 'origin', ORIGINS, true],
      ['Provider', 'provider', PROVIDERS, true],
      ['Cost', 'cost', COSTS, true],
      ['Shape', 'shape', SHAPES, true],
      ['Length', 'length', LENGTHS, props.tab === 'video'],
    ] as const
  ).filter(r => r[3]),
)
</script>

<template>
  <div class="mbar">
    <div class="sbox msearch">
      <svg class="ic"><use href="#s-search" /></svg>
      <input v-model="query.q" type="search" placeholder="Search prompts…" aria-label="Search prompts" />
    </div>
    <SortMenu v-model="query.sort" :options="sorts" :resting="NEWEST" />
    <button
      v-if="open('favsOnly')"
      v-tip="query.favsOnly ? 'Show everything' : 'Favourites only'"
      class="iconbtn boxed favs"
      :class="{ on: query.favsOnly }"
      :aria-label="query.favsOnly ? 'Show everything' : 'Favourites only'"
      :aria-pressed="query.favsOnly"
      @click="query.favsOnly = !query.favsOnly"
    >
      <svg class="ic"><use href="#s-star" /></svg>
    </button>
    <FilterPopover :active="active" @clear="clear">
      <FilterRow v-for="[label, field, options] in rows" :key="field" :label="label">
        <select v-model="query[field]">
          <option v-for="o in options" :key="o.id" :value="o.id">{{ o.label }}</option>
        </select>
      </FilterRow>
      <FilterRow v-if="choices.models.length" label="Model">
        <select v-model="query.model">
          <option value="">Any</option>
          <option v-for="m in choices.models" :key="m" :value="m">{{ modelName(m) }}</option>
        </select>
      </FilterRow>
      <FilterRow v-if="open('chat') && choices.chats.length" label="Chat">
        <select v-model="query.chat">
          <option value="">Any</option>
          <option v-for="c in choices.chats" :key="c.id" :value="c.id">{{ c.title }}</option>
        </select>
      </FilterRow>
      <FilterRow label="Date">
        <select v-model="query.when">
          <option v-for="o in WHEN" :key="o.id" :value="o.id">{{ o.label }}</option>
        </select>
      </FilterRow>
    </FilterPopover>
    <slot></slot>
  </div>
</template>

<style scoped>
.mbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5333rem;
}
.mbar :deep(.iconbtn) {
  width: 2.1333rem;
  height: 2.1333rem;
}
.msearch {
  flex: 1;
  min-width: 12rem;
  max-width: 21.3333rem;
}
/* Same height as the buttons beside it */
.msearch :deep(input) {
  height: 2.1333rem;
  padding-top: 0;
  padding-bottom: 0;
}
.favs.on {
  color: var(--sstar);
  border-color: color-mix(in srgb, var(--sstar) 50%, transparent);
}
.favs.on .ic {
  fill: currentColor;
}
</style>
