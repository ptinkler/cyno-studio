<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { ref, computed } from 'vue'
import type { Instruction, InstructionGroup } from '../../composables/chatSettingsApi'
import { instructionColor } from '../../utils/format'
import PickDialog from '../PickDialog.vue'
import type { PickItem } from '../PickDialog.vue'

type Kind = 'snippet' | 'group'

/** A chip or card was acted on: which kind of thing, and which one (null = a new one). */
interface Target {
  kind: Kind
  id: number
}

/** One card in the pick dialog. */
interface InstructionCard extends PickItem {
  id: number
  type: Kind
}

// Attached instruction groups and snippets as chips, plus a dialog to pick
// more (names aren't unique, so each card shows a preview of its text). Editing and creating happen in InstructionEditor (and the Instructions page); this
// only attaches/detaches, and emits 'edit' ({ kind, id }: a chip was
// clicked) or 'manage' to open that dialog.
const props = withDefaults(
  defineProps<{
    /** All saved snippets. */
    instructions?: readonly Instruction[] | undefined
    /** All saved groups. */
    groups?: readonly InstructionGroup[] | undefined
    /** Attached snippet ids. */
    snippetIds?: readonly number[] | undefined
    /** Attached group ids. */
    groupIds?: readonly number[] | undefined
    /** Show the "Manage & create…" item. */
    manageable?: boolean | undefined
    /** Attached but paused in this chat: shown dimmed, not sent. */
    pausedSnippets?: readonly number[] | undefined
    pausedGroups?: readonly number[] | undefined
  }>(),
  {
    instructions: () => [],
    groups: () => [],
    snippetIds: () => [],
    groupIds: () => [],
    manageable: true,
    pausedSnippets: () => [],
    pausedGroups: () => [],
  },
)
// 'pause' / 'resume': an attachment paused / resumed in this chat
const emit = defineEmits<{
  'update:snippetIds': [ids: number[]]
  'update:groupIds': [ids: number[]]
  manage: []
  edit: [target: { kind: Kind; id: number | null }]
  pause: [target: Target]
  resume: [target: Target]
}>()

const open = ref(false)
const close = (): void => {
  open.value = false
}
const toggle = (): void => {
  open.value = !open.value
}

const snippetById = computed(() => new Map(props.instructions.map(s => [s.id, s])))
const groupById = computed(() => new Map(props.groups.map(g => [g.id, g])))
const attachedGroups = computed(() => props.groupIds.flatMap(id => groupById.value.get(id) ?? []))
const attachedSnippets = computed(() => props.snippetIds.flatMap(id => snippetById.value.get(id) ?? []))
const anyAttached = computed(() => attachedGroups.value.length > 0 || attachedSnippets.value.length > 0)
const unattachedGroups = computed(() => props.groups.filter(g => !props.groupIds.includes(g.id)))
const unattachedSnippets = computed(() =>
  props.instructions.filter(s => !s.chat_only && !props.snippetIds.includes(s.id)),
)

function groupTitle(group: InstructionGroup): string {
  const n = group.snippet_ids.length
  return `Group — ${String(n)} snippet${n === 1 ? '' : 's'}`
}

const attachGroup = (g: InstructionGroup): void => {
  emit('update:groupIds', [...props.groupIds, g.id])
}
const detachGroup = (g: InstructionGroup): void => {
  emit(
    'update:groupIds',
    props.groupIds.filter(id => id !== g.id),
  )
}
const attachSnippet = (s: Instruction): void => {
  emit('update:snippetIds', [...props.snippetIds, s.id])
}
const detachSnippet = (s: Instruction): void => {
  emit(
    'update:snippetIds',
    props.snippetIds.filter(id => id !== s.id),
  )
}

const isPaused = (kind: Kind, id: number): boolean =>
  (kind === 'group' ? props.pausedGroups : props.pausedSnippets).includes(id)

function togglePause(kind: Kind, item: { id: number }): void {
  if (isPaused(kind, item.id)) emit('resume', { kind, id: item.id })
  else emit('pause', { kind, id: item.id })
}

// Open the editor for a new snippet / group (same modal as editing one)
function create(kind: Kind): void {
  close()
  emit('edit', { kind, id: null })
}

function manage(): void {
  close()
  emit('manage')
}

// Every group and snippet as a card: attached or not
const preview = (text: string): string => text.replace(/\s+/g, ' ').trim().slice(0, 140)
const groupCard = (g: InstructionGroup, on: boolean): InstructionCard => ({
  key: `g${String(g.id)}`,
  id: g.id,
  type: 'group',
  section: 'Groups',
  icon: '#s-box',
  name: g.name,
  sub: groupTitle(g),
  on,
})
const snippetCard = (sn: Instruction, on: boolean): InstructionCard => ({
  key: `s${String(sn.id)}`,
  id: sn.id,
  type: 'snippet',
  section: 'Snippets',
  dot: instructionColor(sn.name),
  name: sn.name,
  sub: preview(sn.content),
  on,
})
const cards = computed<InstructionCard[]>(() => [
  ...attachedGroups.value.map(g => groupCard(g, true)),
  ...unattachedGroups.value.map(g => groupCard(g, false)),
  ...attachedSnippets.value.map(sn => snippetCard(sn, true)),
  ...unattachedSnippets.value.map(sn => snippetCard(sn, false)),
])

function onToggle(item: InstructionCard): void {
  if (item.type === 'group') {
    const group = groupById.value.get(item.id)
    if (group) (item.on ? detachGroup : attachGroup)(group)
    return
  }
  const snippet = snippetById.value.get(item.id)
  if (snippet) (item.on ? detachSnippet : attachSnippet)(snippet)
}
</script>

<template>
  <div class="ins-picker">
    <div class="chips">
      <span
        v-for="g in attachedGroups"
        :key="`g${g.id}`"
        v-tip="`${g.name} · ${groupTitle(g)}`"
        class="chip group"
        :class="{ paused: isPaused('group', g.id) }"
      >
        <button
          v-tip="isPaused('group', g.id) ? `Resume ${g.name}` : `Pause ${g.name} for now`"
          class="chip-pause"
          @click="togglePause('group', g)"
        >
          {{ isPaused('group', g.id) ? '▶' : '⏸' }}
        </button>
        <button class="chip-main" @click="emit('edit', { kind: 'group', id: g.id })">
          <span class="chip-name"
            ><svg class="ic sm"><use href="#s-box" /></svg> {{ g.name }}</span
          >
        </button>
        <button v-tip="`Detach ${g.name}`" class="xbtn chip-x" :aria-label="`Detach ${g.name}`" @click="detachGroup(g)">
          <svg class="ic"><use href="#s-close" /></svg>
        </button>
      </span>
      <span
        v-for="s in attachedSnippets"
        :key="`s${s.id}`"
        v-tip="s.chat_only ? `${s.name} · this chat only` : s.name"
        class="chip"
        :class="{ paused: isPaused('snippet', s.id) }"
      >
        <button
          v-tip="isPaused('snippet', s.id) ? `Resume ${s.name}` : `Pause ${s.name} for now`"
          class="chip-pause"
          @click="togglePause('snippet', s)"
        >
          {{ isPaused('snippet', s.id) ? '▶' : '⏸' }}
        </button>
        <button class="chip-main" @click="emit('edit', { kind: 'snippet', id: s.id })">
          <span class="dot" :style="{ background: instructionColor(s.name) }"></span>
          <span class="chip-name">{{ s.name }}</span>
        </button>
        <span v-if="s.chat_only" class="chip-src"
          ><svg class="ic sm"><use href="#s-chat" /></svg
        ></span>
        <button
          v-tip="`Detach ${s.name}`"
          class="xbtn chip-x"
          :aria-label="`Detach ${s.name}`"
          @click="detachSnippet(s)"
        >
          <svg class="ic"><use href="#s-close" /></svg>
        </button>
      </span>
      <button class="add" :aria-label="'Add instructions'" @click="toggle">
        <svg class="ic sm"><use href="#s-plus" /></svg><span v-if="!anyAttached">Add instructions</span>
      </button>
    </div>

    <PickDialog
      :open="open"
      title="Instructions"
      :items="cards"
      empty="No instructions saved yet"
      search-placeholder="Search instructions"
      @toggle="onToggle"
      @close="close"
    >
      <template v-if="manageable" #actions>
        <button type="button" class="btn btn-secondary" @click="create('snippet')">+ New snippet</button>
        <button type="button" class="btn btn-secondary" @click="create('group')">+ New group</button>
        <button type="button" class="btn btn-secondary" @click="manage">All instructions</button>
      </template>
    </PickDialog>
  </div>
</template>

<style scoped>
.ins-picker {
  position: relative;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}

.chip {
  display: inline-flex;
  align-items: center;
  max-width: 11.3333rem; /* long names are cut short; the full name is in the tooltip */
  overflow: hidden;
}

.chip-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Paused: still attached, but dimmed and struck through — not sent for now */
.chip.paused .chip-main {
  opacity: 0.5;
}

.chip.paused .chip-name {
  text-decoration: line-through;
}

.chip-pause {
  flex-shrink: 0;
  background: none;
  border: none;
  color: var(--smuted);
  cursor: pointer;
  padding: 0 2px 0 0.4667rem;
  font-size: 0.8rem;
  line-height: 1;
}

.chip-pause:hover {
  color: var(--sfg);
}

/* The icon already carries the left padding of the chip */
.chip-pause + .chip-main {
  padding-left: 0.2667rem;
}

.chip-src {
  flex-shrink: 0;
  padding: 0 0 0 2px;
  font-size: 0.8rem;
  opacity: 0.75;
}

.dot {
  flex-shrink: 0;
  width: 0.4667rem;
  height: 0.4667rem;
  border-radius: 50%;
}

.chip.group {
  border-color: var(--saccent);
}

.chip-main {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  gap: 0.4rem;
  padding: 0.2rem 0.2667rem 0.2rem 0.6667rem;
  color: var(--sfg);
  background: none;
  border: none;
  font: inherit;
  cursor: pointer;
}

.chip-main:hover {
  text-decoration: underline;
}

.add {
  display: inline-flex;
  align-items: center;
  gap: 0.2667rem;
  padding: 0.2667rem 0.6667rem;
  border-radius: 66.6rem;
  border: 1px dashed var(--sborder);
  background: none;
  color: var(--smuted);
  cursor: pointer;
  font-size: 0.8rem;
}

.add:hover {
  color: var(--sfg);
  border-color: var(--saccent);
}
</style>
