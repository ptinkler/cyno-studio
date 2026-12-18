<script setup lang="ts">
import { ref, computed, inject, onMounted, watch } from 'vue'
import { showToastKey, noToast } from '../../injection'
import { vTip } from '../../directives/tip'
import { confirmDialog } from '../../composables/useDialog'
import MediaGrid from './MediaGrid.vue'
import MediaTabs from './MediaTabs.vue'
import MediaToolbar from './MediaToolbar.vue'
import MediaDownloadMenu from './MediaDownloadMenu.vue'
import SelectionBar from '../studio/SelectionBar.vue'
import GenerationModal from '../studio/GenerationModal.vue'
import type { LibraryEntry } from '../../composables/mediaApi'
import type { GenerationItem, ImagePick } from '../../composables/studioTypes'
import { deleteMedia, deleteMediaMany, downloadMediaMany } from '../../composables/mediaApi'
import { useMediaBrowser } from '../../composables/useMediaBrowser'
import { useViewerStep } from '../../composables/useViewerStep'
import type { MediaQuery, MediaTab } from '../../composables/useMediaBrowser'
import { TILE_SIZES, useTileSize } from '../../composables/useTileSize'
import { libraryToGeneration } from '../../utils/libraryItem'
import { messageOf } from '../../utils/errors'

// The media library as a page body: tabs, toolbar, S/M/L tiles, selecting, and the full viewer. The Media page shows
// all of it; a thread gallery is the same with its chat fixed (and live generations first); Favourites with ☆ fixed.
const props = withDefaults(
  defineProps<{
    /** Fixed for this place, and left out of the toolbar. */
    scope?: Partial<MediaQuery> | undefined
    /** What the place opens on, and Clear goes back to (still changeable in the filters). */
    start?: Partial<MediaQuery> | undefined
    /** localStorage key the open tab is remembered under. */
    rememberTab?: string | undefined
    /** Generations still running or failed (a gallery's chat), shown first. */
    live?: readonly GenerationItem[] | undefined
    /** The viewer offers the chat's own actions (use settings, regenerate; delete removes the exchange). */
    manage?: boolean | undefined
    /** Stars through the chat (so its messages show it too) instead of straight through the library. */
    favouriteWith?: ((item: GenerationItem, next: boolean) => Promise<void>) | undefined
    /** What an empty, unfiltered place says. */
    emptyText?: string | undefined
    theme?: string | undefined
  }>(),
  {
    scope: () => ({}),
    start: () => ({}),
    rememberTab: undefined,
    live: () => [],
    manage: false,
    favouriteWith: undefined,
    emptyText: undefined,
    theme: '',
  },
)
const emit = defineEmits<{
  'use-image': [pick: ImagePick]
  'open-thread': [id: string]
  'make-character': [item: GenerationItem]
  'use-settings': [item: GenerationItem]
  regenerate: [item: GenerationItem]
  /** manage: the viewer's delete, for the chat to remove the exchange. */
  delete: [item: GenerationItem]
  /** Files were deleted or starred here: the chat they came from may want to reload. */
  changed: []
}>()
const showToast = inject(showToastKey, noToast)

const browser = useMediaBrowser({ rememberTab: props.rememberTab, scope: props.scope, start: props.start })
const { tab, query, items, counts, choices, loading, hasMore, filterCount, load, loadMore } = browser
const locked = computed(() => Object.keys(props.scope) as (keyof MediaQuery)[])
const { size, setSize } = useTileSize()
const liveShown = computed(() => props.live.filter(i => i.kind === tab.value))

// The viewer: a library tile, or a live tile (a failed generation's reason)
const viewing = ref<GenerationItem | null>(null)
const viewingEntry = ref<LibraryEntry | null>(null)
function view(entry: LibraryEntry): void {
  viewingEntry.value = entry
  viewing.value = libraryToGeneration(entry)
}
function viewLive(item: GenerationItem): void {
  viewingEntry.value = null
  viewing.value = item
}
function closeViewer(): void {
  viewing.value = null
  viewingEntry.value = null
}
const { canPrev, canNext, step } = useViewerStep({
  items,
  hasMore,
  loadMore,
  open: () => viewingEntry.value,
  show: view,
})
function fromViewer(then: () => void): void {
  closeViewer()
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
    emit('changed')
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

// 🗑 on a tile: one picture or video, after a confirm. Its tile goes at once; deleting it from the viewer closes that.
async function deleteOne(item: LibraryEntry): Promise<void> {
  const ok = await confirmDialog({
    title: `Delete this ${item.kind === 'video' ? 'video' : item.kind === 'audio' ? 'sound clip' : 'picture'}?`,
    message: "This removes the file and can't be undone.",
    confirmLabel: 'Delete',
    danger: true,
  })
  if (!ok) return
  try {
    const { file_kept: kept } = await deleteMedia(item.id)
    forgetDeleted(item)
    emit('changed')
    if (kept) showToast('The file was kept: another picture in the chat uses it as a reference')
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
}
// A deleted item leaves the grid, the viewer and the selection
function forgetDeleted(item: LibraryEntry): void {
  browser.removeItems(new Set([item.id]))
  if (viewingEntry.value?.id === item.id) closeViewer()
  if (picked.value.has(item.id)) toggle(item)
}
// The viewer's delete: the chat's own (the whole exchange) for what a chat message holds where it manages, else the file
const managed = computed(() => props.manage && viewing.value?.message_id != null)
function deleteFromViewer(item: GenerationItem): void {
  if (managed.value) {
    fromViewer(() => {
      emit('delete', item)
    })
  } else if (viewingEntry.value) void deleteOne(viewingEntry.value)
}

// ☆ on a tile or in the viewer: star or unstar what a chat made (the same favourites everywhere)
async function star(entry: LibraryEntry): Promise<void> {
  if (!props.favouriteWith || entry.message_id == null || !entry.media_id) {
    await browser.favourite(entry)
    return
  }
  const next = !entry.favourite
  await props.favouriteWith(libraryToGeneration(entry), next)
  browser.setFavourite(entry.id, next)
}
async function favourite(entry: LibraryEntry): Promise<void> {
  try {
    await star(entry)
  } catch (e) {
    showToast(messageOf(e), 'error')
    return
  }
  if (viewingEntry.value?.id !== entry.id) return
  const now = items.value.find(i => i.id === entry.id)
  if (now) view(now)
  else closeViewer()
}

watch(tab, clearPicked)
// This tab is empty but another isn't: said so, rather than switching tabs by itself
const KIND_WORDS: Readonly<Record<MediaTab, string>> = { image: 'pictures', video: 'videos', audio: 'sound clips' }
const others = computed(() =>
  (['image', 'video', 'audio'] as const).filter(
    k => k !== tab.value && (counts.value[k] > 0 || props.live.some(i => i.kind === k)),
  ),
)
const othersText = computed(() => others.value.map(k => KIND_WORDS[k]).join(' and '))
// A place opens on the first tab that has something (pictures, then videos, then sound), so a gallery of only
// videos doesn't greet you with an empty pictures tab; after that it stays where you put it
async function open(): Promise<void> {
  await load()
  const has = (k: MediaTab): boolean => counts.value[k] > 0 || props.live.some(i => i.kind === k)
  if (!has(tab.value)) tab.value = (['image', 'video', 'audio'] as const).find(has) ?? tab.value
}
onMounted(open)
defineExpose({ refresh: browser.refresh })
</script>

<template>
  <div class="mlib">
    <div class="lbar">
      <MediaTabs v-model="tab" :counts="counts" />
      <MediaToolbar
        v-model:query="query"
        class="toolbar"
        :tab="tab"
        :choices="choices"
        :locked="locked"
        :rest="browser.rest.value"
      >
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
        <div class="seg" role="group" aria-label="Tile size">
          <button
            v-for="s in TILE_SIZES"
            :key="s"
            :class="{ on: size === s }"
            :aria-pressed="size === s"
            @click="setSize(s)"
          >
            {{ s.toUpperCase() }}
          </button>
        </div>
        <MediaDownloadMenu v-if="items.length" :count="browser.total.value" :url="browser.downloadUrl" />
      </MediaToolbar>
    </div>

    <div class="mbody">
      <div v-if="loading && !items.length && !liveShown.length" class="empty">Loading…</div>
      <div v-else-if="!items.length && !liveShown.length" class="empty">
        <template v-if="query.favsOnly || scope.favsOnly"
          >No favourite {{ tab === 'video' ? 'videos' : 'pictures' }} yet: star one from its tile.</template
        >
        <template v-else>{{
          filterCount || query.q
            ? 'Nothing matches these filters.'
            : others.length
              ? `No ${KIND_WORDS[tab]} here: the ${othersText} are on ${others.length > 1 ? 'their tabs' : 'their tab'}.`
              : (emptyText ?? `No ${KIND_WORDS[tab]} yet.`)
        }}</template>
      </div>
      <MediaGrid
        v-else
        :items="items"
        :live="liveShown"
        :size="size"
        :selected="picked"
        :selectable="picked.size > 0"
        checkboxes
        favourites
        previews
        deletable
        :has-more="hasMore"
        @favourite="favourite"
        @preview="view"
        @delete="deleteOne"
        @open="view"
        @open-live="viewLive"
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
      :item="viewing"
      :can-manage="managed"
      :theme="theme"
      :deletable="!managed && !!viewingEntry"
      :can-prev="canPrev"
      :can-next="canNext"
      @prev="void step(-1)"
      @next="void step(1)"
      @delete="deleteFromViewer"
      @close="closeViewer"
      @favourite="viewingEntry && void favourite(viewingEntry)"
      @use-image="pick => fromViewer(() => emit('use-image', pick))"
      @use-settings="item => fromViewer(() => emit('use-settings', item))"
      @regenerate="item => fromViewer(() => emit('regenerate', item))"
      @open-thread="id => fromViewer(() => emit('open-thread', id))"
      @make-character="item => fromViewer(() => emit('make-character', item))"
    />
  </div>
</template>

<style scoped>
.mlib {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.lbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5333rem;
  padding: 0.6667rem 1.2rem;
}
.toolbar {
  flex: 1;
}
.mbody {
  flex: 1;
  overflow-y: auto;
  padding: 0.2667rem 1.2rem 1.6rem;
}
</style>
