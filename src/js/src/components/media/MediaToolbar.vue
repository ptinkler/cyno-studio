<script setup lang="ts">
import { computed } from 'vue'
import { vTip } from '../../directives/tip'
import FilterRow from '../studio/FilterRow.vue'
import PillChoice from '../studio/PillChoice.vue'
import type { Pill } from '../studio/pill'
import SearchPick from '../studio/SearchPick.vue'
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
  /** What this place opens on (the picker: your uploads): not counted as a filter, and Clear goes back to it. */
  rest?: Partial<MediaQuery> | undefined
  /** The chat this was opened from: the Chat filter offers it first, as "This chat". */
  here?: string | null | undefined
  /** From offers Characters: their pictures (the picker, for a prompt's references). */
  characters?: boolean | undefined
}>()
const query = defineModel<MediaQuery>('query', { required: true })
const open = (field: keyof MediaQuery): boolean => !props.locked?.includes(field)
const modelName = useModelName()

// Where a picture came from, as one row: what made it (Source) and where it is kept (From) were two rows that
// could contradict each other
const PLACES: readonly Pill[] = [
  { id: 'all', label: 'Any' },
  { id: 'generated', label: 'Generated' },
  { id: 'upload', label: 'Uploaded' },
  { id: 'library', label: 'Library' },
  { id: 'orphan', label: 'Orphaned' },
]
const CHARACTERS: Pill = { id: 'character', label: 'Characters' }
const FROM = computed<Pill[]>(() => (props.characters ? [...PLACES, CHARACTERS] : [...PLACES]))
const from = computed({
  get: () => (query.value.origin !== 'all' ? query.value.origin : query.value.source),
  set: (id: string) => {
    const made = id === 'generated' || id === 'upload'
    query.value.source = made ? id : 'all'
    query.value.origin = made ? 'all' : id
  },
})
const WHEN: readonly Pill[] = [
  { id: 'all', label: 'Any' },
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'Month' },
  { id: 'older', label: 'Older' },
]
const PROVIDERS: readonly Pill[] = [
  { id: 'all', label: 'Any' },
  { id: 'venice', label: 'Venice' },
  { id: 'openrouter', label: 'OpenRouter' },
  { id: 'pollo', label: 'Pollo' },
]
const COSTS: readonly Pill[] = [
  { id: 'all', label: 'Any' },
  { id: 'free', label: 'Free' },
  { id: 'low', label: '< $0.05' },
  { id: 'mid', label: '$0.05–0.50' },
  { id: 'high', label: '> $0.50' },
]
const SHAPES: readonly Pill[] = [
  { id: 'all', label: 'Any' },
  { id: 'portrait', label: 'Portrait', icon: 's-portrait' },
  { id: 'square', label: 'Square', icon: 's-square' },
  { id: 'landscape', label: 'Landscape', icon: 's-landscape' },
]
const LENGTHS: readonly Pill[] = [
  { id: 'all', label: 'Any' },
  { id: 'short', label: '≤ 5s' },
  { id: 'medium', label: '6–10s' },
  { id: 'long', label: '11–20s' },
  { id: 'longer', label: '21–30s' },
  { id: 'longest', label: '> 30s' },
]
const models = computed(() => [
  { id: '', label: 'Any' },
  ...props.choices.models.map(m => ({ id: m, label: modelName(m) })),
])
// "This chat" first when opened from one, then Any, then every chat with media, newest first
const chats = computed(() => [
  ...(props.here ? [{ id: props.here, label: 'This chat' }] : []),
  { id: '', label: 'Any' },
  ...props.choices.chats.filter(c => c.id !== props.here).map(c => ({ id: c.id, label: c.title })),
])
// ⇅: newest first until picked otherwise; each order starts the way most wanted (longest, priciest, A–Z).
// Length is a video's only.
const DATE: SortOption = { by: 'date', label: 'Date', first: 'desc', words: ['oldest first', 'newest first'] }
const LENGTH: SortOption = { by: 'length', label: 'Length', first: 'desc', words: ['shortest first', 'longest first'] }
const COST: SortOption = { by: 'cost', label: 'Cost', first: 'desc', words: ['cheapest first', 'priciest first'] }
const NAME: SortOption = { by: 'name', label: 'Name', words: ['A–Z', 'Z–A'] }
const sorts = computed<SortOption[]>(() => (props.tab === 'video' ? [DATE, LENGTH, COST, NAME] : [DATE, COST, NAME]))

const active = computed(() => filtersSet(query.value, props.rest))
function clear(): void {
  const { q, sort, favsOnly } = query.value
  Object.assign(query.value, restingQuery(), props.rest, { q, sort, favsOnly })
}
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
      <FilterRow label="From"><PillChoice v-model="from" :options="FROM" /></FilterRow>
      <FilterRow label="Provider"><PillChoice v-model="query.provider" :options="PROVIDERS" /></FilterRow>
      <FilterRow label="Cost"><PillChoice v-model="query.cost" :options="COSTS" /></FilterRow>
      <FilterRow label="Shape"><PillChoice v-model="query.shape" :options="SHAPES" /></FilterRow>
      <FilterRow v-if="tab === 'video'" label="Length"
        ><PillChoice v-model="query.length" :options="LENGTHS"
      /></FilterRow>
      <FilterRow label="Date"><PillChoice v-model="query.when" :options="WHEN" /></FilterRow>
      <FilterRow v-if="choices.models.length" label="Model">
        <SearchPick v-model="query.model" :options="models" label="Model" />
      </FilterRow>
      <FilterRow v-if="open('chat') && (choices.chats.length || here)" label="Chat">
        <SearchPick v-model="query.chat" :options="chats" label="Chat" />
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
