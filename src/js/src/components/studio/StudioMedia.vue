<script setup lang="ts">
import { ref, computed, inject, onMounted, watch } from 'vue'
import { showToastKey, noToast } from '../../injection'
import { vTip } from '../../directives/tip'
import { confirmDialog } from '../../composables/useDialog'
import MediaGrid from '../media/MediaGrid.vue'
import SelectionBar from './SelectionBar.vue'
import type { LibraryEntry } from '../../composables/mediaApi'
import type { GenerationItem, ImagePick } from '../../composables/studioTypes'
import { deleteMedia, deleteMediaMany, downloadMediaMany } from '../../composables/mediaApi'
import { useMediaBrowser } from '../../composables/useMediaBrowser'
import MediaTabs from '../media/MediaTabs.vue'
import MediaToolbar from '../media/MediaToolbar.vue'
import GenerationModal from './GenerationModal.vue'
import PageBar from './PageBar.vue'
import { libraryToGeneration } from '../../utils/libraryItem'
import { messageOf } from '../../utils/errors'

const props = withDefaults(defineProps<{ theme?: string | undefined }>(), { theme: '' })
const emit = defineEmits<{
  close: []
  'use-image': [pick: ImagePick]
  'open-thread': [id: string]
  'make-character': [item: GenerationItem]
}>()
const showToast = inject(showToastKey, noToast)

const browser = useMediaBrowser({ rememberTab: 'media.tab' })
const { tab, query, items, counts, choices, loading, hasMore, filterCount, load, loadMore } = browser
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

// 🗑 on a tile: one picture or video, after a confirm. Its tile goes at once; deleting it from the viewer closes that.
async function deleteOne(item: LibraryEntry): Promise<void> {
  const ok = await confirmDialog({
    title: `Delete this ${item.kind === 'video' ? 'video' : 'picture'}?`,
    message: "This removes the file and can't be undone.",
    confirmLabel: 'Delete',
    danger: true,
  })
  if (!ok) return
  try {
    const { file_kept: kept } = await deleteMedia(item.id)
    forgetDeleted(item)
    if (kept) showToast('The file was kept: another picture in the chat uses it as a reference')
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
}
// A deleted item leaves the grid, the viewer and the selection
function forgetDeleted(item: LibraryEntry): void {
  browser.removeItems(new Set([item.id]))
  if (viewing.value?.id === item.id) viewing.value = null
  if (picked.value.has(item.id)) toggle(item)
}

// ☆ on a tile: star or unstar what a chat made (the same favourites the galleries and Favourites page show)
async function favourite(item: LibraryEntry): Promise<void> {
  try {
    await browser.favourite(item)
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
}

watch(tab, clearPicked)
onMounted(load)
</script>

<template>
  <div class="media">
    <PageBar @back="$emit('close')">
      <template #title>Media library</template>
      <template #info>
        <MediaTabs v-model="tab" class="tabs" :counts="counts" />
      </template>
    </PageBar>
    <MediaToolbar v-model:query="query" class="toolbar" :tab="tab" :choices="choices">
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
    </MediaToolbar>

    <div class="mbody">
      <div v-if="loading && !items.length" class="empty">Loading…</div>
      <div v-else-if="!items.length" class="empty">
        <template v-if="query.favsOnly"
          >No favourite {{ tab === 'video' ? 'videos' : 'pictures' }} yet: star one from its tile.</template
        >
        <template v-else>{{
          filterCount || query.q
            ? 'Nothing matches these filters.'
            : `No ${tab === 'video' ? 'videos' : 'pictures'} yet.`
        }}</template>
      </div>
      <MediaGrid
        v-else
        :items="items"
        :selected="picked"
        :selectable="picked.size > 0"
        checkboxes
        favourites
        previews
        deletable
        :has-more="hasMore"
        @favourite="favourite"
        @preview="viewing = $event"
        @delete="deleteOne"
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
      deletable
      @delete="viewing && void deleteOne(viewing)"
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
.tabs {
  margin-left: 0.4rem;
}
.toolbar {
  padding: 0.6667rem 1.2rem;
}
.mbody {
  flex: 1;
  overflow-y: auto;
  padding: 0.2667rem 1.2rem 1.6rem;
}
</style>
