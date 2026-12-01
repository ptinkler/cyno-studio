<script setup lang="ts">
import { ref, computed, inject, onMounted, watch } from 'vue'
import { showToastKey, noToast } from '../../injection'
import { vTip } from '../../directives/tip'
import { confirmDialog } from '../../composables/useDialog'
import MediaGrid from '../media/MediaGrid.vue'
import SelectionBar from './SelectionBar.vue'
import GenerationFilters from './GenerationFilters.vue'
import FilterRow from './FilterRow.vue'
import type { LibraryEntry, MediaFilters } from '../../composables/mediaApi'
import type { GenerationItem, ImagePick } from '../../composables/studioTypes'
import { fetchMediaPage, deleteMediaMany, downloadMediaMany } from '../../composables/useMedia'
import { useModelName } from '../../composables/useModelName'
import SortMenu from '../SortMenu.vue'
import GenerationModal from './GenerationModal.vue'
import { libraryToGeneration } from '../../utils/libraryItem'
import type { SortOption } from '../../utils/sortOptions'
import { messageOf } from '../../utils/errors'
import { favouriteChatMedia } from '../../composables/chatMediaApi'
import { readStored, writeStored } from '../../utils/storage'

const props = withDefaults(defineProps<{ theme?: string | undefined }>(), { theme: '' })
const emit = defineEmits<{
  close: []
  'use-image': [pick: ImagePick]
  'open-thread': [id: string]
  'make-character': [item: GenerationItem]
}>()
const showToast = inject(showToastKey, noToast)

const PAGE = 30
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
const NEWEST = 'date-desc'

// Pictures and videos are separate tabs (the one last open is remembered)
type Tab = 'image' | 'video'
const TAB_KEY = 'media.tab'
const tab = ref<Tab>(readStored(TAB_KEY) === 'video' ? 'video' : 'image')
watch(tab, t => {
  writeStored(TAB_KEY, t)
})
const sorts = computed<SortOption[]>(() => (tab.value === 'video' ? [DATE, LENGTH, COST, NAME] : [DATE, COST, NAME]))
const counts = ref({ image: 0, video: 0 })

const items = ref<LibraryEntry[]>([])
const total = ref(0)
const source = ref('all')
const origin = ref('all')
const model = ref('')
const chat = ref('')
const when = ref('all')
const provider = ref('all')
const cost = ref('all')
const shape = ref('all')
const length = ref('all')
const favsOnly = ref(false)
const sort = ref(NEWEST)
// The models and chats the menu offers, from the whole library (the server sends them with each page)
const choices = ref<{ models: string[]; chats: { id: string; title: string }[] }>({ models: [], chats: [] })
const modelName = useModelName()
const extraActive = computed(
  () =>
    [source, origin, when, provider, cost, shape, length].filter(f => f.value !== 'all').length +
    (model.value ? 1 : 0) +
    (chat.value ? 1 : 0),
)
const q = ref('')
const loading = ref(false)
// Opening a tile shows the same full viewer as galleries, Favourites and chat (not editable here: no redo or
// delete, which belong to the chat it came from)
const viewing = ref<LibraryEntry | null>(null)
const viewed = computed(() => (viewing.value ? libraryToGeneration(viewing.value) : null))
function fromViewer(then: () => void): void {
  viewing.value = null
  then()
}
const picked = ref<ReadonlySet<string>>(new Set()) // ids chosen for a bulk action
const busy = ref(false)
let lastPicked: string | null = null // the tile a shift-click selects a range from
function toggle(item: LibraryEntry, event?: MouseEvent): void {
  const next = new Set(picked.value)
  const from = items.value.findIndex(i => i.id === lastPicked)
  const to = items.value.findIndex(i => i.id === item.id)
  if (event?.shiftKey && from !== -1 && to !== -1) {
    for (const i of items.value.slice(Math.min(from, to), Math.max(from, to) + 1)) next.add(i.id)
  } else if (!next.delete(item.id)) {
    next.add(item.id)
  }
  lastPicked = item.id
  picked.value = next
}
const selectAll = (): void => {
  picked.value = new Set(items.value.map(i => i.id))
}
// The toolbar's select-all toggles: everything shown is picked → nothing is
const allPicked = computed(() => items.value.length > 0 && items.value.every(i => picked.value.has(i.id)))
function toggleAll(): void {
  if (allPicked.value) clearPicked()
  else selectAll()
}
const clearPicked = (): void => {
  picked.value = new Set()
  lastPicked = null
}
async function bulkDownload(): Promise<void> {
  busy.value = true
  try {
    await downloadMediaMany([...picked.value])
  } catch (e) {
    showToast(messageOf(e), 'error')
  } finally {
    busy.value = false
  }
}
async function bulkDelete(): Promise<void> {
  const n = picked.value.size
  const ok = await confirmDialog({
    title: `Delete ${String(n)} item${n === 1 ? '' : 's'}?`,
    message: "This removes the files and can't be undone.",
    confirmLabel: 'Delete',
    danger: true,
  })
  if (!ok) return
  busy.value = true
  try {
    const { kept } = await deleteMediaMany([...picked.value])
    clearPicked()
    await load()
    if (kept) {
      showToast(
        `${String(kept)} file${kept === 1 ? ' was' : 's were'} kept: other pictures in the chat use ${kept === 1 ? 'it' : 'them'} as references`,
      )
    }
  } catch (e) {
    showToast(messageOf(e), 'error')
  } finally {
    busy.value = false
  }
}

function params(offset: number): MediaFilters & { offset: number; limit: number } {
  const [by = 'date', way = 'desc'] = sort.value.split('-')
  return {
    offset,
    limit: PAGE,
    q: q.value,
    kind: tab.value,
    source: source.value,
    origin: origin.value,
    model: model.value,
    conversation: chat.value,
    when: when.value,
    provider: provider.value,
    cost: cost.value,
    shape: shape.value,
    length: tab.value === 'video' ? length.value : 'all',
    favourites: favsOnly.value || null,
    ...(sort.value === NEWEST ? {} : { sort: by, desc: way === 'desc' }),
  }
}
async function load(): Promise<void> {
  loading.value = true
  try {
    const { items: page, total: count, choices: offered, counts: tabs } = await fetchMediaPage(params(0))
    items.value = page
    total.value = count
    choices.value = offered
    counts.value = tabs
  } finally {
    loading.value = false
  }
}
async function loadMore(): Promise<void> {
  if (items.value.length >= total.value) return
  const { items: page } = await fetchMediaPage(params(items.value.length))
  items.value = [...items.value, ...page]
}
function clearExtra(): void {
  source.value = 'all'
  origin.value = 'all'
  model.value = ''
  chat.value = ''
  when.value = 'all'
  provider.value = 'all'
  cost.value = 'all'
  shape.value = 'all'
  length.value = 'all'
}
// ☆ on a tile: star or unstar what a chat made (the same favourites the galleries and Favourites page show)
async function favourite(item: LibraryEntry): Promise<void> {
  if (item.message_id == null || !item.media_id) return
  const next = !item.favourite
  try {
    await favouriteChatMedia(item.message_id, item.media_id, next)
    items.value = items.value.map(i => (i.id === item.id ? { ...i, favourite: next } : i))
    if (favsOnly.value && !next) {
      items.value = items.value.filter(i => i.id !== item.id)
      total.value -= 1
    }
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
}

// Pictures have no length to sort by: switching to them from a length order goes back to newest first
watch(tab, t => {
  clearPicked()
  if (t === 'image' && sort.value.startsWith('length')) sort.value = NEWEST
})
// Any tab, filter or order change asks the server again (a Clear changes several at once: one reload)
watch([tab, source, origin, model, chat, when, provider, cost, shape, length, favsOnly, sort], () => void load())
onMounted(load)
</script>

<template>
  <div class="media">
    <div class="mhead">
      <button class="iconbtn" aria-label="Back" @click="$emit('close')">
        <svg class="ic"><use href="#s-chevL" /></svg>
      </button>
      <h1>Media library</h1>
      <div class="seg tabs" role="tablist" aria-label="Pictures or videos">
        <button
          v-for="t in [{ id: 'image', label: 'Pictures' } as const, { id: 'video', label: 'Videos' } as const]"
          :key="t.id"
          role="tab"
          :class="{ on: tab === t.id }"
          :aria-selected="tab === t.id"
          @click="tab = t.id"
        >
          {{ t.label }} <span class="tabn">{{ counts[t.id] }}</span>
        </button>
      </div>
    </div>
    <div class="mbar">
      <div class="sbox msearch">
        <svg class="ic"><use href="#s-search" /></svg>
        <input v-model="q" type="search" placeholder="Search prompts…" @keyup.enter="load" />
      </div>
      <SortMenu v-model="sort" :options="sorts" :resting="NEWEST" />
      <button
        v-tip="favsOnly ? 'Show everything' : 'Favourites only'"
        class="iconbtn boxed favs"
        :class="{ on: favsOnly }"
        :aria-label="favsOnly ? 'Show everything' : 'Favourites only'"
        :aria-pressed="favsOnly"
        @click="favsOnly = !favsOnly"
      >
        <svg class="ic"><use href="#s-star" /></svg>
      </button>
      <GenerationFilters :type-filter="false" :fav-filter="false" :extra-active="extraActive" @clear="clearExtra">
        <FilterRow label="Source">
          <select v-model="source">
            <option v-for="o in SOURCES" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
        </FilterRow>
        <FilterRow label="From">
          <select v-model="origin">
            <option v-for="o in ORIGINS" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
        </FilterRow>
        <FilterRow label="Provider">
          <select v-model="provider">
            <option v-for="o in PROVIDERS" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
        </FilterRow>
        <FilterRow label="Cost">
          <select v-model="cost">
            <option v-for="o in COSTS" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
        </FilterRow>
        <FilterRow label="Shape">
          <select v-model="shape">
            <option v-for="o in SHAPES" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
        </FilterRow>
        <FilterRow v-if="tab === 'video'" label="Length">
          <select v-model="length">
            <option v-for="o in LENGTHS" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
        </FilterRow>
        <FilterRow v-if="choices.models.length" label="Model">
          <select v-model="model">
            <option value="">Any</option>
            <option v-for="m in choices.models" :key="m" :value="m">{{ modelName(m) }}</option>
          </select>
        </FilterRow>
        <FilterRow v-if="choices.chats.length" label="Chat">
          <select v-model="chat">
            <option value="">Any</option>
            <option v-for="c in choices.chats" :key="c.id" :value="c.id">{{ c.title }}</option>
          </select>
        </FilterRow>
        <FilterRow label="Date">
          <select v-model="when">
            <option v-for="o in WHEN" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
        </FilterRow>
      </GenerationFilters>
      <button
        v-if="items.length"
        v-tip="allPicked ? 'Select none' : 'Select all'"
        class="iconbtn boxed"
        :class="{ on: allPicked }"
        :aria-label="allPicked ? 'Select none' : 'Select all'"
        :aria-pressed="allPicked"
        @click="toggleAll"
      >
        <svg class="ic"><use href="#s-selectall" /></svg>
      </button>
    </div>

    <div class="mbody">
      <div v-if="loading && !items.length" class="empty">Loading…</div>
      <div v-else-if="!items.length" class="empty">
        <template v-if="favsOnly"
          >No favourite {{ tab === 'video' ? 'videos' : 'pictures' }} yet: star one with ☆.</template
        >
        <template v-else>{{
          extraActive || q ? 'Nothing matches these filters.' : `No ${tab === 'video' ? 'videos' : 'pictures'} yet.`
        }}</template>
      </div>
      <MediaGrid
        v-else
        :items="items"
        :selected="picked"
        :selectable="picked.size > 0"
        checkboxes
        favourites
        :has-more="items.length < total"
        @favourite="favourite"
        @open="viewing = $event"
        @toggle="toggle"
        @more="loadMore"
      />
    </div>

    <SelectionBar
      v-if="picked.size"
      :count="picked.size"
      :busy="busy"
      @select-all="selectAll"
      @download="bulkDownload"
      @delete="bulkDelete"
      @clear="clearPicked"
    />

    <GenerationModal
      :item="viewed"
      :theme="props.theme"
      @close="viewing = null"
      @favourite="
        viewing && void favourite(viewing).then(() => (viewing = items.find(i => i.id === viewing?.id) ?? null))
      "
      @use-image="pick => fromViewer(() => emit('use-image', pick))"
      @open-thread="id => fromViewer(() => emit('open-thread', id))"
      @make-character="item => fromViewer(() => emit('make-character', item))"
    />
  </div>
</template>

<style scoped>
.media {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.mhead {
  display: flex;
  align-items: center;
  gap: 0.6667rem;
  min-height: 3.4667rem;
  padding: 0.6667rem 1.2rem 0.6667rem 0.6667rem;
  border-bottom: 1px solid var(--sborder2);
}
h1 {
  font-size: 1rem;
  font-weight: 600;
}
.favs.on {
  color: var(--sstar);
  border-color: color-mix(in srgb, var(--sstar) 50%, transparent);
}
.favs.on .ic {
  fill: currentColor;
}
.tabs {
  margin-left: 0.4rem;
}
.tabn {
  margin-left: 0.2667rem;
  color: var(--sfaint);
  font-weight: 400;
  font-variant-numeric: tabular-nums;
}
.gcount {
  font-size: 0.8rem;
  color: var(--smuted);
}
.spacer {
  flex: 1;
}
.mbar :deep(.iconbtn) {
  width: 2.1333rem;
  height: 2.1333rem;
}
.mbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5333rem;
  padding: 0.6667rem 1.2rem;
}
.msearch {
  flex: 1;
  min-width: 12rem;
  max-width: 21.3333rem;
}
/* Same height as the buttons beside it (they're made the same in .mbar below) */
.msearch :deep(input) {
  height: 2.1333rem;
  padding-top: 0;
  padding-bottom: 0;
}
.mbody {
  flex: 1;
  overflow-y: auto;
  padding: 0.2667rem 1.2rem 1.6rem;
}
</style>
