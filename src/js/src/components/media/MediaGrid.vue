<script setup lang="ts">
import { ref, computed, watch, nextTick, onBeforeUnmount } from 'vue'
import { vRatio } from '../../directives/ratio'
import { vTip } from '../../directives/tip'
import type { LibraryEntry } from '../../composables/mediaApi'
import type { GenerationItem } from '../../composables/studioTypes'
import type { TileSize } from '../../composables/useTileSize'
import { TILE_PX } from '../../composables/useTileSize'
import { mediaOrigin } from '../../utils/mediaOrigin'
import { fmtDuration } from '../../utils/format'
import { reloadImageLater } from '../../utils/imageRetry'

// A grid of media-library items with infinite scroll: tiles are added a
// small batch at a time as you near the bottom, and each tile's small
// server-made thumbnail loads only when the tile is near the screen.
// With `selectable`, clicking toggles an item's selection ('toggle', with
// the click event, e.g. for shift-click ranges); otherwise it opens it
// ('open'). `checkboxes`: each tile's tick box (top left) shows on hover, and
// clicking it toggles that item even when not `selectable` — so selecting
// can start from any tile. A selected tile always shows its tick; until
// something is selected, the empty ones show only on hover. `live`: generations still running or failed, first,
// as state tiles (a failed one opens with 'open-live' for its reason). `size`: S/M/L tiles (none: the picker's small).
const props = withDefaults(
  defineProps<{
    items?: readonly LibraryEntry[] | undefined
    selected?: ReadonlySet<string> | undefined
    selectable?: boolean | undefined
    checkboxes?: boolean | undefined
    pageSize?: number | undefined
    /** The caller has more rows it can load (server-side paging): once the last loaded tile is revealed, reaching the sentinel asks for them ('more'). */
    hasMore?: boolean | undefined
    /** Offer ☆ on what a chat made ('favourite'); uploads show ⬆ there instead. */
    favourites?: boolean | undefined
    /** Offer 👁 on hover to see it large ('preview'), where a click picks rather than opens. */
    previews?: boolean | undefined
    /** Offer 🗑 on hover ('delete'; the caller asks first). */
    deletable?: boolean | undefined
    live?: readonly GenerationItem[] | undefined
    size?: TileSize | undefined
  }>(),
  {
    items: () => [],
    selected: () => new Set<string>(),
    selectable: false,
    checkboxes: false,
    pageSize: 20,
    hasMore: false,
    favourites: false,
    previews: false,
    deletable: false,
    live: () => [],
    size: undefined,
  },
)
const emit = defineEmits<{
  toggle: [item: LibraryEntry, event: MouseEvent]
  open: [item: LibraryEntry]
  more: []
  favourite: [item: LibraryEntry]
  preview: [item: LibraryEntry]
  delete: [item: LibraryEntry]
  'open-live': [item: GenerationItem]
}>()
const columns = computed(() => (props.size ? { '--tile': `${String(TILE_PX[props.size])}px` } : {}))

const shown = ref(props.pageSize)
const visible = computed(() => props.items.slice(0, shown.value))
// New filters or search start from the top again; a page appended to the end
// (same first item, longer) keeps the current scroll position.
watch(
  () => props.items,
  (next, prev) => {
    const appended = next.length > prev.length && next[0] === prev[0]
    if (!appended) shown.value = props.pageSize
    recheck() // a page that came while the sentinel stayed in view: no crossing would report it
  },
)

// Add the next batch when the sentinel after the last tile comes within
// ~a row of the screen. Without IntersectionObserver (old browsers, tests) show all.
const sentinel = ref<HTMLElement | null>(null)
let observer: IntersectionObserver | null = null
// Still in range after a new batch (a tall screen)? Observing afresh reports the current state again, so it keeps filling.
function recheck(): void {
  void nextTick(() => {
    if (!observer || !sentinel.value) return
    observer.unobserve(sentinel.value)
    observer.observe(sentinel.value)
  })
}
watch(sentinel, el => {
  observer?.disconnect()
  if (!el) return
  if (typeof IntersectionObserver === 'undefined') {
    shown.value = Infinity
    return
  }
  const watching = new IntersectionObserver(
    entries => {
      if (!entries.some(e => e.isIntersecting)) return
      // Reveal the next batch of already-loaded tiles; once they're all shown,
      // ask the caller for another server page.
      if (shown.value < props.items.length) shown.value += props.pageSize
      else if (props.hasMore) emit('more')
      recheck()
    },
    { rootMargin: '300px 0px' },
  )
  observer = watching
  watching.observe(el)
})
onBeforeUnmount(() => observer?.disconnect())

function onTileClick(item: LibraryEntry, event: MouseEvent): void {
  if (props.selectable) {
    emit('toggle', item, event)
  } else {
    event.preventDefault()
    emit('open', item)
  }
}

// A thumbnail that fails (e.g. the server was busy) is retried once, then
// the tile shows a placeholder
const retried = ref(new Set<string>())
const failed = ref(new Set<string>())
function onThumbError(item: LibraryEntry, event: Event): void {
  if (!retried.value.has(item.id)) {
    retried.value = new Set(retried.value).add(item.id)
    if (event.target instanceof HTMLImageElement) reloadImageLater(event.target, item.thumb_url, 2000)
  } else {
    failed.value = new Set(failed.value).add(item.id)
  }
}
</script>

<template>
  <div class="media-grid" :style="columns">
    <template v-for="item in live" :key="item.id">
      <div v-if="item.status === 'pending'" v-tip="item.prompt || undefined" class="tile state">
        <span class="spinner"></span>
        <span class="slabel">{{ item.kind === 'video' ? 'Rendering video…' : 'Creating image…' }}</span>
        <span v-if="item.prompt" class="sprompt">{{ item.prompt }}</span>
      </div>
      <button v-else type="button" class="tile state failed" @click="emit('open-live', item)">
        <span class="slabel">{{ item.moderated ? 'Blocked' : 'Failed' }}</span>
        <span v-if="item.prompt" class="sprompt">{{ item.prompt }}</span>
        <span class="shint">Click for details</span>
      </button>
    </template>
    <component
      :is="selectable ? 'button' : 'a'"
      v-for="item in visible"
      :key="item.id"
      v-ratio
      v-tip="[item.prompt || item.name, mediaOrigin(item)].filter(Boolean).join(' — ')"
      :type="selectable ? 'button' : undefined"
      :href="selectable ? undefined : item.url"
      class="tile"
      :class="{ selected: props.selected.has(item.id) }"
      @click="onTileClick(item, $event)"
    >
      <!-- Sound has no picture: a speaker and what it says (its prompt) or its file name -->
      <span v-if="item.kind === 'audio'" class="no-thumb sound"
        ><svg class="ic lg"><use href="#s-audio" /></svg
        ><span class="sound-name">{{ item.prompt || item.name }}</span></span
      >
      <span v-else-if="failed.has(item.id)" class="no-thumb"
        ><svg class="ic"><use :href="item.kind === 'video' ? '#s-film' : '#s-image'" /></svg
      ></span>
      <img v-else :src="item.thumb_url" alt="" loading="lazy" decoding="async" @error="onThumbError(item, $event)" />
      <!-- Top right, one group: look, star, delete (each on hover; a favourite's ★ stays) -->
      <span v-if="previews || favourites || deletable" class="corner">
        <button
          v-if="previews"
          type="button"
          class="badge view"
          :aria-label="`See ${item.name} large`"
          @click.stop.prevent="emit('preview', item)"
        >
          <svg class="ic sm"><use href="#s-eye" /></svg>
        </button>
        <button
          v-if="favourites && item.message_id != null"
          type="button"
          class="badge fav"
          :class="{ on: item.favourite }"
          :aria-label="item.favourite ? 'Unfavourite' : 'Favourite'"
          :aria-pressed="!!item.favourite"
          @click.stop.prevent="emit('favourite', item)"
        >
          <svg class="ic sm"><use href="#s-star" /></svg>
        </button>
        <span v-else-if="favourites && item.source === 'upload'" class="badge source" aria-label="Uploaded"
          ><svg class="ic sm"><use href="#s-upload" /></svg
        ></span>
        <button
          v-if="deletable"
          type="button"
          class="badge del"
          :aria-label="`Delete ${item.name}`"
          @click.stop.prevent="emit('delete', item)"
        >
          <svg class="ic sm"><use href="#s-trash" /></svg>
        </button>
      </span>
      <span v-if="item.kind === 'video' || item.kind === 'audio'" class="duration"
        ><svg class="ic sm"><use href="#s-play" /></svg
        ><template v-if="item.duration">{{ fmtDuration(item.duration) }}</template></span
      >
      <span
        v-if="selectable || checkboxes"
        class="check"
        :class="{ hover: !props.selected.has(item.id) && (!selectable || !props.selected.size) }"
        role="checkbox"
        :aria-checked="props.selected.has(item.id)"
        :aria-label="`Select ${item.name}`"
        @click.stop.prevent="emit('toggle', item, $event)"
        ><svg v-if="props.selected.has(item.id)" class="ic sm"><use href="#s-check" /></svg
      ></span>
    </component>
    <div v-if="visible.length < props.items.length || hasMore" ref="sentinel" class="sentinel" aria-hidden="true"></div>
  </div>
</template>

<style scoped>
.media-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(var(--tile, var(--tile-xs)), 1fr));
  gap: 0.5333rem;
}

.tile {
  display: block;
  text-decoration: none;
  color: inherit;
  position: relative;
  aspect-ratio: 1;
  padding: 0;
  border: 2px solid transparent;
  border-radius: 0.6667rem;
  overflow: hidden;
  background: var(--spanel2);
  cursor: pointer;
}

.tile:hover {
  border-color: var(--sborder);
}

.tile.selected {
  border-color: var(--saccent);
}

.tile img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  pointer-events: none;
}

.no-thumb {
  display: grid;
  place-items: center;
  height: 100%;
  opacity: 0.5;
}
.sound {
  align-content: center;
  gap: 0.5333rem;
  padding: 0.6667rem;
  opacity: 0.8;
  color: var(--smuted);
}
.sound-name {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 0.8rem;
  text-align: center;
  word-break: break-word;
}

.sentinel {
  grid-column: 1 / -1;
  height: 1px;
}

/* A generation still running, or one that failed (click for why) */
.state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.5333rem;
  padding: 0.6667rem;
  border-color: var(--sborder);
  text-align: center;
  font: inherit;
  cursor: default;
}
.state.failed {
  border-color: var(--sdanger);
  cursor: pointer;
}
.state.failed:hover {
  background: color-mix(in srgb, var(--sdanger) 8%, var(--spanel2));
}
.slabel {
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--smuted);
}
.failed .slabel {
  color: var(--sdanger);
}
.sprompt {
  font-size: 0.8rem;
  line-height: 1.35;
  color: var(--sfaint);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.shint {
  font-size: 0.8rem;
  color: var(--sfaint);
}

.corner {
  position: absolute;
  top: 0.4rem;
  right: 0.4rem;
  display: flex;
  gap: 0.2667rem;
}
.badge {
  display: grid;
  place-items: center;
  width: 1.4667rem;
  height: 1.4667rem;
  border: none;
  padding: 0;
  border-radius: 0.4rem;
  background: rgba(0, 0, 0, 0.6);
  color: #fff;
}
/* The buttons show on hover (or focus); a favourite's ★ stays, filled and yellow */
.badge.view,
.badge.fav,
.badge.del {
  cursor: pointer;
  opacity: 0;
  transition: opacity 0.12s;
}
.badge.view {
  cursor: zoom-in;
}
.tile:hover .badge,
.badge:focus-visible,
.badge.fav.on {
  opacity: 1;
}
.badge.fav.on {
  color: var(--sstar);
}
.badge.fav.on .ic {
  fill: currentColor;
}
.badge.del:hover {
  background: var(--sdanger);
}

.duration {
  position: absolute;
  right: 0.4rem;
  bottom: 0.4rem;
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  font-size: 0.7333rem;
  padding: 1px 0.4rem;
  border-radius: 0.4rem;
  background: rgba(0, 0, 0, 0.65);
  color: #fff;
  font-variant-numeric: tabular-nums;
}

/* A square box, top left (the buttons are top right) */
.check {
  position: absolute;
  top: 0.4rem;
  left: 0.4rem;
  display: grid;
  place-items: center;
  width: 1.4667rem;
  height: 1.4667rem;
  border-radius: 0.3333rem;
  border: 2px solid #fff;
  background: rgba(0, 0, 0, 0.45);
  color: #fff;
}

/* Until something is selected, the box only shows on hover (or keyboard focus) */
.check.hover {
  opacity: 0;
  transition: opacity 0.12s;
}

.tile:hover .check.hover,
.tile:focus-visible .check.hover {
  opacity: 1;
}

.check:hover {
  border-color: var(--saccent);
}

.tile.selected .check {
  background: var(--saccent);
  border-color: var(--saccent);
}
</style>
