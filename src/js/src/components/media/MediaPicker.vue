<script setup lang="ts">
import { ref, computed, watch, inject } from 'vue'
import { showToastKey, noToast } from '../../injection'
import { useFocusTrap } from '../../composables/useFocusTrap'
import { useCharacterTiles } from '../../composables/useCharacterTiles'
import MediaGrid from './MediaGrid.vue'
import GenerationModal from '../studio/GenerationModal.vue'
import { libraryToGeneration } from '../../utils/libraryItem'
import MediaTabs from './MediaTabs.vue'
import MediaToolbar from './MediaToolbar.vue'
import type { LibraryEntry } from '../../composables/mediaApi'
import { uploadMedia } from '../../composables/mediaApi'
import { restingQuery, useMediaBrowser } from '../../composables/useMediaBrowser'
import { useViewerStep } from '../../composables/useViewerStep'
import type { MediaQuery, MediaTab } from '../../composables/useMediaBrowser'
import DropZone from '../DropZone.vue'
import { readStored, writeStored } from '../../utils/storage'
import { messageOf } from '../../utils/errors'

// Pick pictures (and videos, for references to video; a clip, for sound models) from the media library, browsed as on the Media page, or
// upload new ones (drop them anywhere on the dialog, paste them, or click the drop zone): they show, picked, at
// once. Per-kind caps for references. Emits 'pick' with the chosen items; the caller brings them in where needed.
const props = withDefaults(
  defineProps<{
    open?: boolean | undefined
    title?: string | undefined
    multiple?: boolean | undefined
    /** Total that can be picked when no per-kind limits (null = no limit). */
    max?: number | null | undefined
    /** Which media kinds to show / accept. */
    kinds?: readonly MediaTab[] | undefined
    /** Per-kind caps, e.g. { image: 10, video: 5 } (overrides `max`). */
    limits?: Readonly<Record<string, number>> | null | undefined
    /** The source filter it rests on: your uploads, from every chat (switch in the filters). */
    source?: string | undefined
    /** The chat it was opened from: offered as "This chat", and the filters are kept per chat, in this browser. */
    chat?: string | null | undefined
    /** Offer the characters' pictures too (From: Characters), for a prompt's references. */
    characters?: boolean | undefined
  }>(),
  {
    open: false,
    title: 'Choose images',
    multiple: true,
    max: null,
    kinds: () => ['image'],
    limits: null,
    source: 'upload',
    chat: null,
    characters: false,
  },
)
const emit = defineEmits<{ pick: [items: LibraryEntry[]]; close: [] }>()
const card = ref<HTMLElement | null>(null)
useFocusTrap(
  card,
  computed(() => props.open),
)
const showToast = inject(showToastKey, noToast)

const browser = useMediaBrowser()
const { tab, query, items, counts, choices, loading, hasMore, filterCount, rest, loadMore } = browser
const uploading = ref(0)
// From: Characters shows the characters' pictures instead of the library (searched by name, pictures only)
const cast = useCharacterTiles(() => props.chat)
const castView = computed(() => props.characters && query.origin === 'character')
watch(castView, now => {
  if (now) void cast.load()
})
const shown = computed(() => {
  if (!castView.value) return items.value
  const q = query.q.trim().toLowerCase()
  return cast.tiles.value.filter(t => t.kind === tab.value && (!q || t.name.toLowerCase().includes(q)))
})
const busy = computed(() => (castView.value ? cast.loading.value : loading.value))
// 👁 on a tile: the same large viewer as the Media page, just to look (a click on the tile still picks it)
const viewing = ref<LibraryEntry | null>(null)
const viewed = computed(() => (viewing.value ? libraryToGeneration(viewing.value) : null))
const { canPrev, canNext, step } = useViewerStep({
  items,
  hasMore,
  loadMore,
  open: () => viewing.value,
  show: entry => (viewing.value = entry),
})
const dragging = ref(false)

// What's ticked, by id: kept as the items themselves so a pick survives scrolling, searching and filtering
const picked = ref(new Map<string, LibraryEntry>())
const selected = computed(() => new Set(picked.value.keys()))
const kindCount = (kind: string | null): number => [...picked.value.values()].filter(i => i.kind === kind).length
const NOUNS: Readonly<Record<string, readonly [string, string]>> = {
  image: ['picture', 'pictures'],
  video: ['video', 'videos'],
  audio: ['sound clip', 'sound clips'],
}
const noun = (kind: string, n: number): string => (NOUNS[kind] ?? [kind, kind])[n === 1 ? 0 : 1]
// "2 pictures picked (up to 10)", or per kind for references: "1 of 4 pictures · 0 of 1 video"
const limitSummary = (limits: Readonly<Record<string, number>>): string =>
  props.kinds.map(k => `${String(kindCount(k))} of ${String(limits[k] ?? 0)} ${noun(k, limits[k] ?? 0)}`).join(' · ')
function countSummary(): string {
  const n = picked.value.size
  if (!n) return 'Nothing picked yet'
  const what = props.kinds.length === 1 ? noun(props.kinds[0] ?? 'image', n) : n === 1 ? 'item' : 'items'
  const cap = props.max !== null && props.multiple ? ` (up to ${String(props.max)})` : ''
  return `${String(n)} ${what} picked${cap}`
}
const summary = computed(() => (props.limits ? limitSummary(props.limits) : countSummary()))

const ACCEPT: Readonly<Record<string, string>> = {
  image: 'image/png,image/jpeg,image/webp,image/gif',
  video: 'video/mp4',
  audio: 'audio/*',
}
const accept = computed(() =>
  props.kinds
    .map(kind => ACCEPT[kind])
    .filter(Boolean)
    .join(','),
)
const PREFIXES = ['image', 'video', 'audio'] as const
const kindOf = (file: File): MediaTab | null => PREFIXES.find(k => file.type.startsWith(`${k}/`)) ?? null
// "pictures", "pictures or videos", "videos or sound clips": what this dialog takes
const takes = computed(() => props.kinds.map(k => noun(k, 2)).join(' or '))

watch(
  () => props.open,
  open => {
    if (!open) return
    picked.value = new Map()
    const base = { source: props.source }
    const kept = props.chat ? stored(props.chat) : null
    browser.reset({ ...base, ...kept?.query }, kept?.tab ?? props.kinds[0] ?? 'image', base)
  },
)

// The filters and tab last used in a chat, in this browser (the search is not kept)
const KEPT = 'picker-filters:'
interface Kept {
  query: Partial<MediaQuery>
  tab: MediaTab | undefined
}
function stored(chat: string): Kept | null {
  const raw = readStored(KEPT + chat)
  if (!raw || typeof raw !== 'object') return null
  const { query: q, tab: t } = raw as { query?: unknown; tab?: unknown }
  const known = restingQuery()
  const filters = Object.fromEntries(
    Object.entries(q && typeof q === 'object' ? q : {}).filter(
      ([k, v]) => k !== 'q' && k in known && typeof v === typeof known[k as keyof MediaQuery],
    ),
  ) as Partial<MediaQuery>
  return { query: filters, tab: props.kinds.find(k => k === t) }
}
watch([() => ({ ...query, q: '' }), tab], ([kept, t]) => {
  if (props.open && props.chat) writeStored(KEPT + props.chat, { query: kept, tab: t })
})

/** Why this item can't be added to the pick, or null when it can. */
function refusal(item: LibraryEntry): string | null {
  if (props.limits) return limitRefusal(item, props.limits)
  return props.max !== null && picked.value.size >= props.max ? `Pick up to ${String(props.max)}` : null
}

/** The per-kind caps say no: this kind is full. */
function limitRefusal(item: LibraryEntry, limits: Readonly<Record<string, number>>): string | null {
  const kind = item.kind ?? 'item'
  const cap = limits[kind]
  if (cap === undefined || kindCount(item.kind) < cap) return null
  return `Up to ${String(cap)} ${noun(kind, cap)}`
}

function toggle(item: LibraryEntry): void {
  const next = new Map(picked.value)
  if (next.delete(item.id)) {
    picked.value = next
    return
  }
  if (!props.multiple) {
    picked.value = new Map([[item.id, item]])
    return
  }
  const why = refusal(item)
  if (why) {
    showToast(why, 'error')
    return
  }
  picked.value = next.set(item.id, item)
}

async function favourite(item: LibraryEntry): Promise<void> {
  try {
    await browser.favourite(item)
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
}

// Each file shows as a tile, picked, the moment it's stored (on its own tab if it's the other kind)
async function upload(files: Iterable<File>): Promise<void> {
  dragging.value = false
  for (const file of [...files]) {
    const kind = kindOf(file)
    if (!kind || !props.kinds.includes(kind)) continue
    uploading.value++
    try {
      const item = await uploadMedia(file)
      if (tab.value !== kind) tab.value = kind
      browser.showUploaded([item])
      toggle(item)
    } catch (e) {
      showToast(`Upload failed: ${messageOf(e)}`, 'error')
    } finally {
      uploading.value--
    }
  }
}
// Only a drag that carries files lights the dialog up (not text or a tile dragged about)
const carriesFiles = (event: DragEvent): boolean => [...(event.dataTransfer?.types ?? [])].includes('Files')
function onDragOver(event: DragEvent): void {
  if (carriesFiles(event)) dragging.value = true
}
function onDragLeave(event: DragEvent): void {
  if (!card.value?.contains(event.relatedTarget as Node | null)) dragging.value = false
}

function confirm(): void {
  emit('pick', [...picked.value.values()])
  emit('close')
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
      <div
        ref="card"
        class="dialog"
        role="dialog"
        aria-modal="true"
        :aria-label="title"
        @dragover.prevent="onDragOver"
        @dragleave="onDragLeave"
        @drop.prevent="upload($event.dataTransfer?.files ?? [])"
      >
        <div class="head">
          <h3>{{ title }}</h3>
          <MediaTabs v-if="kinds.length > 1" v-model="tab" :counts="counts" :kinds="kinds" />
          <span class="spacer"></span>
          <button class="iconbtn x" aria-label="Close" @click="emit('close')">
            <svg class="ic"><use href="#s-close" /></svg>
          </button>
        </div>

        <MediaToolbar
          v-model:query="query"
          :tab="tab"
          :choices="choices"
          :rest="rest"
          :here="chat"
          :characters="characters"
        />

        <div class="body">
          <p v-if="busy && !shown.length" class="empty">Loading…</p>
          <p v-else-if="castView && !shown.length" class="empty">No character pictures yet.</p>
          <p v-else-if="!shown.length" class="empty">
            {{
              filterCount || query.q.trim() || query.favsOnly
                ? 'Nothing matches these filters.'
                : query.source === 'upload'
                  ? `No uploads yet: drop or paste ${takes} below.`
                  : `Nothing here yet: drop or paste ${takes} below.`
            }}
          </p>
          <MediaGrid
            v-else
            :items="shown"
            :selected="selected"
            :has-more="hasMore && !castView"
            selectable
            favourites
            previews
            @toggle="toggle"
            @favourite="favourite"
            @preview="viewing = $event"
            @more="loadMore"
          />
        </div>

        <DropZone :accept="accept" :multiple="multiple" :highlight="dragging" compact @files="upload">
          <template v-if="uploading">Uploading {{ uploading }}…</template>
          <template v-else>Drag & drop {{ takes }} here</template>
        </DropZone>
        <div class="actions">
          <span class="muted">{{ summary }}</span>
          <span class="spacer"></span>
          <button class="btn btn-secondary" @click="emit('close')">Cancel</button>
          <button class="btn btn-primary" :disabled="!selected.size" @click="confirm">
            {{ selected.size > 1 ? `Add ${selected.size}` : 'Add' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
  <!-- Outside the dialog's Teleport: nested teleports to <body> crash on teardown -->
  <GenerationModal
    v-if="open"
    :item="viewed"
    look-only
    :can-prev="canPrev"
    :can-next="canNext"
    @prev="void step(-1)"
    @next="void step(1)"
    @close="viewing = null"
    @favourite="
      viewing && void favourite(viewing).then(() => (viewing = items.find(i => i.id === viewing?.id) ?? null))
    "
  />
</template>

<style scoped>
.backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal-raised);
  background: rgba(0, 0, 0, 0.6);
  display: grid;
  place-items: center;
  padding: 1.0667rem;
}

.dialog {
  position: relative;
  width: min(60rem, 100%);
  height: min(48rem, calc(100dvh - 2.1333rem));
  display: flex;
  flex-direction: column;
  gap: 0.6667rem;
  background: var(--sbg);
  border: 1px solid var(--sborder);
  border-radius: var(--r-xl);
  box-shadow: var(--shadow-modal);
  padding: 0.9333rem 1.2rem 1.0667rem;
}

.head {
  display: flex;
  align-items: center;
  gap: 0.8rem;
}

.head h3 {
  font-size: 1rem;
  font-weight: 600;
}

.x {
  width: 1.8667rem;
  height: 1.8667rem;
  margin-right: -6px;
}

.body {
  flex: 1;
  overflow-y: auto;
  min-height: 0;
}

.actions {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
}

.spacer {
  flex: 1;
}
</style>
