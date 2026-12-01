<script setup lang="ts">
import { vTip } from '../../directives/tip'
import SidebarSpaceFolder from './SidebarSpaceFolder.vue'
import SidebarThreadItem from './SidebarThreadItem.vue'
import { ref, computed } from 'vue'
import type { ConversationSummary } from '../../composables/chatConversationsApi'
import type { Space, ThreadKind } from '../../composables/studioTypes'
import type { NavFilter } from '../../composables/useStudioRoutes'
import { useThreadThumbs } from '../../composables/useThreadThumbs'
import { typedValue } from '../../utils/focusSelect'

const props = withDefaults(
  defineProps<{
    threads?: readonly ConversationSummary[] | undefined
    spaces?: readonly Space[] | undefined
    active?: string | null | undefined
    collapsed?: boolean | undefined
    search?: string | undefined
    filter?: NavFilter | 'favourites' | undefined
  }>(),
  { threads: () => [], spaces: () => [], active: null, collapsed: false, search: '', filter: 'all' },
)
const emit = defineEmits<{
  'update:collapsed': [collapsed: boolean]
  'update:search': [search: string]
  'update:filter': [filter: NavFilter | 'favourites']
  open: [id: string]
  new: [kind: ThreadKind]
  pin: [thread: ConversationSummary]
  rename: [thread: ConversationSummary, name: string]
  delete: [thread: ConversationSummary]
  settings: []
  'open-space': [space: Space]
  'add-space': []
  'rename-space': [space: Space, name: string]
  'delete-space': [space: Space]
  'space-settings': [space: Space]
  move: [thread: ConversationSummary, spaceId: number | null]
  media: []
  tools: []
}>()

// Each thread's newest picture, shown on its row
const thumbs = useThreadThumbs(() => props.threads.map(t => t.id))

const openSpaces = ref<ReadonlySet<number>>(new Set())
const pinnedSectionOpen = ref(true)
const spacesSectionOpen = ref(true)
const recentSectionOpen = ref(true)
function toggleSpace(id: number): void {
  const next = new Set(openSpaces.value)
  if (!next.delete(id)) next.add(id)
  openSpaces.value = next
}

// Inline rename (no modal / prompt)
const renamingId = ref<string | null>(null)
const renameText = ref('')
function startRename(thread: ConversationSummary): void {
  renamingId.value = thread.id
  renameText.value = thread.title
}
function commitRename(thread: ConversationSummary): void {
  if (renamingId.value !== thread.id) return // already committed (e.g. Enter then blur)
  const name = renameText.value.trim()
  renamingId.value = null
  if (name && name !== thread.title) emit('rename', thread, name)
}
function cancelRename(): void {
  renamingId.value = null
}
const spaceKey = (space: Space): string => `space:${String(space.id)}`
function startRenameSpace(space: Space): void {
  renamingId.value = spaceKey(space)
  renameText.value = space.name
}
function commitRenameSpace(space: Space): void {
  if (renamingId.value !== spaceKey(space)) return
  const name = renameText.value.trim()
  renamingId.value = null
  if (name && name !== space.name) emit('rename-space', space, name)
}

// Drag a thread onto a space folder (or Recent) to move it
const dragId = ref<string | null>(null)
const dropOn = ref<number | 'unfiled' | null>(null)
function onDrop(spaceId: number | null): void {
  const thread = props.threads.find(t => t.id === dragId.value)
  if (thread && thread.space_id !== spaceId) emit('move', thread, spaceId)
  dragId.value = null
  dropOn.value = null
}

// Chat/Gallery filter the list by a thread's kind; All and Favourites show
// every thread (Favourites swaps the centre pane for the gallery, not the nav).
function matchesKind(thread: ConversationSummary): boolean {
  if (props.filter === 'chat') return thread.kind !== 'gallery'
  if (props.filter === 'gallery') return thread.kind === 'gallery'
  return true
}
const filtered = computed(() => {
  const q = props.search.trim().toLowerCase()
  return props.threads.filter(t => matchesKind(t) && (!q || t.title.toLowerCase().includes(q)))
})
const pinned = computed(() => filtered.value.filter(t => t.pinned))
const bySpace = computed(() => {
  const groups = new Map(props.spaces.map(space => [space.id, { space, items: [] as ConversationSummary[] }]))
  const unfiled: ConversationSummary[] = []
  for (const thread of filtered.value) {
    if (thread.pinned) continue
    const group = thread.space_id === null ? undefined : groups.get(thread.space_id)
    if (group) group.items.push(thread)
    else unfiled.push(thread)
  }
  return { groups: [...groups.values()], unfiled }
})
</script>

<template>
  <aside class="side" :class="{ collapsed }">
    <button
      v-tip="'Expand sidebar'"
      class="rail"
      type="button"
      aria-label="Expand sidebar"
      @click="emit('update:collapsed', false)"
    >
      <svg class="ic lg chev"><use href="#s-chev" /></svg>
      <span class="rail-label">Studio</span>
      <svg class="ic lg"><use href="#s-plus" /></svg>
      <svg class="ic lg"><use href="#s-chat" /></svg>
    </button>
    <div class="panel">
      <div class="panelhead brandhead">
        <span class="brand"><img class="logo" src="/favicon.svg" alt="" /> Cyno Studio</span>
        <button
          v-tip="'Collapse sidebar'"
          class="headbtn"
          type="button"
          aria-label="Collapse sidebar"
          @click="emit('update:collapsed', true)"
        >
          <svg class="ic"><use href="#s-chevL" /></svg>
        </button>
      </div>
      <div class="pbody">
        <div class="newrow">
          <a class="newbtn" href="/" @click.prevent="emit('new', 'chat')">
            <svg class="ic"><use href="#s-newchat" /></svg> New chat
          </a>
          <a class="newbtn" href="/?new=gallery" @click.prevent="emit('new', 'gallery')">
            <svg class="ic"><use href="#s-newgrid" /></svg> New gallery
          </a>
        </div>
        <div class="sbox nsearch">
          <svg class="ic"><use href="#s-search" /></svg>
          <input
            :value="search"
            type="search"
            placeholder="Search threads…"
            @input="emit('update:search', typedValue($event))"
          />
        </div>
        <div class="nfilter">
          <button class="pillbtn" :class="{ on: filter === 'all' }" @click="emit('update:filter', 'all')">All</button>
          <button class="pillbtn" :class="{ on: filter === 'chat' }" @click="emit('update:filter', 'chat')">
            Chat
          </button>
          <button class="pillbtn" :class="{ on: filter === 'gallery' }" @click="emit('update:filter', 'gallery')">
            Gallery
          </button>
          <a
            v-tip="'Favourites'"
            class="pillbtn ficon"
            :class="{ on: filter === 'favourites' }"
            href="/favourites"
            aria-label="Favourites"
            @click.prevent="emit('update:filter', 'favourites')"
          >
            <svg class="ic"><use href="#s-star" /></svg>
          </a>
          <button
            class="pillbtn ficon"
            title="More filters — coming soon"
            aria-label="More filters — coming soon"
            disabled
          >
            <svg class="ic"><use href="#s-filter" /></svg>
          </button>
        </div>

        <template v-if="pinned.length">
          <button
            class="nlabel section-toggle"
            :aria-expanded="pinnedSectionOpen"
            @click="pinnedSectionOpen = !pinnedSectionOpen"
          >
            <svg class="ic sm"><use href="#s-chev" /></svg>
            <span>Pinned</span>
          </button>
          <SidebarThreadItem
            v-for="t in pinned"
            v-show="pinnedSectionOpen"
            :key="t.id"
            v-model:rename-text="renameText"
            :thread="t"
            :active="t.id === active"
            :renaming="renamingId === t.id"
            always-pinned
            @open="emit('open', t.id)"
            @pin="emit('pin', t)"
            @start-rename="startRename(t)"
            @commit-rename="commitRename(t)"
            @cancel-rename="cancelRename"
            @delete="emit('delete', t)"
          />
        </template>

        <div class="nlabel row">
          <button
            class="section-toggle"
            :aria-expanded="spacesSectionOpen"
            @click="spacesSectionOpen = !spacesSectionOpen"
          >
            <svg class="ic sm"><use href="#s-chev" /></svg>
            <span>Spaces</span>
          </button>
          <button v-tip="'New space'" class="addspace" aria-label="New space" @click="emit('add-space')">
            <svg class="ic sm"><use href="#s-plus" /></svg>
          </button>
        </div>
        <template v-for="g in bySpace.groups" :key="g.space.id">
          <SidebarSpaceFolder
            v-show="spacesSectionOpen"
            v-model:rename-text="renameText"
            :space="g.space"
            :count="g.items.length"
            :open="openSpaces.has(g.space.id)"
            :drop="dropOn === g.space.id"
            :renaming="renamingId === spaceKey(g.space)"
            @toggle="toggleSpace(g.space.id)"
            @open="emit('open-space', g.space)"
            @start-rename="startRenameSpace(g.space)"
            @commit-rename="commitRenameSpace(g.space)"
            @cancel-rename="cancelRename"
            @settings="emit('space-settings', g.space)"
            @delete="emit('delete-space', g.space)"
            @dragover="dropOn = g.space.id"
            @dragleave="dropOn = null"
            @drop="onDrop(g.space.id)"
          />
          <div v-show="spacesSectionOpen && openSpaces.has(g.space.id)" class="fkids">
            <SidebarThreadItem
              v-for="t in g.items"
              :key="t.id"
              v-model:rename-text="renameText"
              :thread="t"
              :thumb="thumbs[t.id]"
              :active="t.id === active"
              :renaming="renamingId === t.id"
              small
              draggable
              @dragstart="dragId = t.id"
              @open="emit('open', t.id)"
              @pin="emit('pin', t)"
              @start-rename="startRename(t)"
              @commit-rename="commitRename(t)"
              @cancel-rename="cancelRename"
              @delete="emit('delete', t)"
            />
            <div v-if="!g.items.length" class="fempty">Empty — drag threads here</div>
          </div>
        </template>

        <button
          class="nlabel section-toggle drop-target"
          :class="{ drop: dropOn === 'unfiled' }"
          :aria-expanded="recentSectionOpen"
          @click="recentSectionOpen = !recentSectionOpen"
          @dragover.prevent="dropOn = 'unfiled'"
          @dragleave="dropOn = null"
          @drop.prevent="onDrop(null)"
        >
          <svg class="ic sm"><use href="#s-chev" /></svg>
          <span>Recent</span>
        </button>
        <SidebarThreadItem
          v-for="t in bySpace.unfiled"
          v-show="recentSectionOpen"
          :key="t.id"
          v-model:rename-text="renameText"
          :thread="t"
          :thumb="thumbs[t.id]"
          :active="t.id === active"
          :renaming="renamingId === t.id"
          small
          draggable
          @dragstart="dragId = t.id"
          @open="emit('open', t.id)"
          @pin="emit('pin', t)"
          @start-rename="startRename(t)"
          @commit-rename="commitRename(t)"
          @cancel-rename="cancelRename"
          @delete="emit('delete', t)"
        />
      </div>
      <div class="pfoot">
        <a class="footbtn" href="/media" @click.prevent="emit('media')">
          <svg class="ic"><use href="#s-grid" /></svg> Media
        </a>
        <a class="footbtn" href="/tools" @click.prevent="emit('tools')">
          <svg class="ic"><use href="#s-spark" /></svg> Tools &amp; library
        </a>
        <a class="footbtn" href="/settings" @click.prevent="emit('settings')">
          <svg class="ic"><use href="#s-cog" /></svg> Settings
        </a>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.side {
  width: clamp(16rem, 19vw, 20rem);
  background: linear-gradient(180deg, color-mix(in srgb, var(--saccent) 4%, var(--sbg)), var(--sbg) 40%);
  border-right: 1px solid var(--sborder);
}
/* These are <a> so they can be opened in a new tab; they must still look and
   sit exactly like the buttons they replaced. */
.headbtn,
.newbtn,
.footbtn,
.pillbtn.ficon {
  text-decoration: none;
  box-sizing: border-box;
}
/* Overrides the shared panel head (a button on the inspector): this one holds buttons of its own */
.side > .panel > .panelhead.brandhead {
  gap: 0.1333rem;
  padding: 0.6667rem 0.5333rem 0.6667rem 0.9333rem;
  cursor: default;
}
.brand {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 0.5333rem;
  font-size: 1rem;
  font-weight: 650;
  letter-spacing: -0.02em;
}
.brand .logo {
  width: 1.4667rem;
  height: 1.4667rem;
}
.headbtn {
  display: grid;
  place-items: center;
  width: 2rem;
  height: 2rem;
  border: none;
  border-radius: var(--r);
  background: none;
  color: var(--smuted);
  cursor: pointer;
}
.headbtn:hover {
  background: var(--shover);
  color: var(--sfg);
}
.pbody {
  flex: 1;
  overflow-y: auto;
  padding: 0.4rem 0.6667rem 0.6667rem;
}
/* Starting a thread has its own row: two plain outlined buttons, not coloured pills */
.newrow {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.4rem;
  margin-bottom: 0.5333rem;
}
.newbtn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.4rem;
  height: 2.2667rem;
  min-width: 0;
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  background: var(--spanel2);
  color: var(--sfg);
  font-size: 0.8667rem;
  font-weight: 500;
  white-space: nowrap;
}
.newbtn:hover {
  border-color: var(--sfaint);
  background: var(--shover);
}
.newbtn .ic {
  color: var(--smuted);
}
.nsearch {
  margin-bottom: 0.5333rem;
}
.nfilter {
  display: flex;
  gap: 0.2667rem;
  padding-bottom: 0.4rem;
}
/* Favourites + the filter placeholder are icon-only (text overflowed the rail) */
.nfilter .ficon {
  padding: 0.2667rem 0.4667rem;
  margin-left: auto;
}
.nfilter .ficon + .ficon {
  margin-left: 0;
}
.nlabel {
  font-size: 0.7333rem;
  text-transform: uppercase;
  letter-spacing: 0.09em;
  color: var(--sfaint);
  padding: 0.8667rem 0.6667rem 0.3333rem 0;
  font-weight: 650;
}
.section-toggle {
  display: flex;
  align-items: center;
  gap: 0.2667rem;
  width: 100%;
  border: 0;
  background: none;
  text-align: left;
  cursor: pointer;
}
.section-toggle[aria-expanded='true'] .ic {
  transform: rotate(90deg);
}
.section-toggle .ic {
  transition: transform 0.15s;
}
.nlabel.section-toggle {
  color: var(--sfaint);
}
.nlabel.row .section-toggle {
  flex: 1;
  width: auto;
  padding: 0;
  color: var(--sfaint);
  font: inherit;
  text-transform: inherit;
}
.nrow {
  position: relative;
  display: flex;
  align-items: center;
  border-radius: var(--r);
}
.nrow:hover {
  background: var(--shover);
}
.nrow:hover :deep(.nactions),
.nrow:focus-within :deep(.nactions) {
  visibility: visible;
}
.nrow.active {
  background: var(--saccent-soft);
}
.nrow.active :deep(.nitem),
.nrow:hover :deep(.nitem) {
  color: var(--sfg);
}
.nrow.active :deep(.nitem .ic) {
  color: var(--saccent);
}
.nrow.sm :deep(.nitem) {
  padding: 0.4rem 0.6667rem;
  font-size: 0.8667rem;
}
.side :deep(.nactions) {
  display: flex;
  align-items: center;
  gap: 1px;
  flex: 0 0 5.4667rem;
  justify-content: flex-end;
  padding-right: 0.3333rem;
  visibility: hidden;
}
.nrow :deep(.nactions) {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  flex: none;
  padding: 0 5px 0 24px;
  border-radius: 0 var(--r) var(--r) 0;
  background: linear-gradient(to right, transparent, var(--shover) 20px);
}
.nrow.active :deep(.nactions) {
  background: linear-gradient(to right, transparent, color-mix(in srgb, var(--saccent) 16%, var(--sbg)) 20px);
}
.side :deep(.nact) {
  width: 1.6667rem;
  height: 1.6667rem;
  display: grid;
  place-items: center;
  border-radius: 0.4rem;
  color: var(--sfaint);
  background: none;
  border: none;
  cursor: pointer;
}
.side :deep(.nact:hover) {
  background: var(--sborder);
  color: var(--sfg);
}
.side :deep(.nact.on) {
  color: var(--saccent);
}
.side :deep(.nact.danger),
.side :deep(.nact.danger:hover) {
  color: var(--sdanger);
}
.side :deep(.nact.danger:hover) {
  background: color-mix(in srgb, var(--sdanger) 12%, var(--sbg2));
}
.nrow:hover :deep(.nactions),
.nrow:focus-within :deep(.nactions) {
  visibility: visible;
}
.fkids {
  padding-left: 0.5333rem;
  margin-left: 1.3333rem;
  border-left: 1px solid var(--sborder2);
}
.fempty {
  padding: 0.4667rem 0.6667rem;
  color: var(--sfaint);
  font-size: 0.8rem;
  font-style: italic;
}
.nlabel.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.addspace {
  width: 1.3333rem;
  height: 1.3333rem;
  display: grid;
  place-items: center;
  border-radius: 0.4rem;
  color: var(--sfaint);
  background: none;
  border: none;
  cursor: pointer;
}
.addspace:hover {
  background: var(--shover);
  color: var(--sfg);
}
.drop-target.drop {
  color: var(--saccent);
  box-shadow: inset 0 0 0 1px var(--saccent);
  border-radius: 0.4667rem;
}
.pfoot {
  padding: 0.5333rem 0.6667rem;
  border-top: 1px solid var(--sborder2);
}
.footbtn {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  width: 100%;
  padding: 0.5333rem 0.6667rem;
  border-radius: var(--r);
  font-size: 0.9rem;
  color: var(--sfg);
  background: none;
  border: none;
  cursor: pointer;
  text-align: left;
}
.footbtn:hover {
  background: var(--shover);
  color: var(--sfg);
}
.footbtn .ic {
  color: var(--sfaint);
}
</style>
