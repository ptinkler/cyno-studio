<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed, ref } from 'vue'
import type { Character } from '../../composables/charactersApi'
import { characterAvatar } from '../../composables/useCharacters'
import PickDialog from '../PickDialog.vue'
import type { PickItem } from '../PickDialog.vue'

// Attached characters as chips, plus a dialog to pick more (a grid of
// pictures: names aren't unique, so a chat's own "Linh" and a library "Linh"
// are told apart by face and badge). Editing and creating happen in
// CharacterEditor; this only emits 'edit' / 'create'.
const props = withDefaults(
  defineProps<{
    /** The attached character ids. */
    modelValue?: readonly number[] | undefined
    /** What can be attached. */
    characters?: readonly Character[] | undefined
    allowCreate?: boolean | undefined
    createLabel?: string | undefined
  }>(),
  {
    modelValue: () => [],
    characters: () => [],
    allowCreate: true,
    createLabel: 'New character',
  },
)
const emit = defineEmits<{
  'update:modelValue': [ids: number[]]
  edit: [character: Character]
  create: []
}>()

/** One card in the pick dialog. */
interface CharacterCard extends PickItem {
  id: number
}

const open = ref(false)
const close = (): void => {
  open.value = false
}
const toggle = (): void => {
  open.value = !open.value
}

const byId = computed(() => new Map(props.characters.map(c => [c.id, c])))
const attached = computed(() => props.modelValue.flatMap(id => byId.value.get(id) ?? []))
const available = computed(() => props.characters.filter(c => !props.modelValue.includes(c.id)))

const attach = (c: Character): void => {
  emit('update:modelValue', [...props.modelValue, c.id])
}
const detach = (c: Character): void => {
  emit(
    'update:modelValue',
    props.modelValue.filter(id => id !== c.id),
  )
}

function create(): void {
  close()
  emit('create')
}

// Every character as a card: attached or not
const card = (c: Character, on: boolean): CharacterCard => ({
  key: c.id,
  id: c.id,
  name: c.name,
  sub: c.description,
  img: characterAvatar(c),
  badge: c.adhoc ? 'This chat' : 'Library',
  on,
})
const cards = computed<CharacterCard[]>(() => [
  ...attached.value.map(c => card(c, true)),
  ...available.value.map(c => card(c, false)),
])

function onToggle(item: CharacterCard): void {
  const character = byId.value.get(item.id)
  if (character) (item.on ? detach : attach)(character)
}
</script>

<template>
  <div class="char-picker">
    <div class="chips">
      <span
        v-for="c in attached"
        :key="c.id"
        v-tip="(c.adhoc ? 'This chat only — ' : '') + (c.description || c.name)"
        class="chip"
        :class="{ adhoc: c.adhoc }"
      >
        <button class="chip-main" @click="emit('edit', c)">
          <img v-if="characterAvatar(c)" :src="characterAvatar(c) ?? undefined" alt="" />
          <span v-else class="avatar-blank"
            ><svg class="ic sm"><use href="#s-user" /></svg
          ></span>
          {{ c.name }}
        </button>
        <button v-tip="`Detach ${c.name}`" class="xbtn chip-x" :aria-label="`Detach ${c.name}`" @click="detach(c)">
          <svg class="ic"><use href="#s-close" /></svg>
        </button>
      </span>
      <button class="add" :aria-label="'Add character'" @click="toggle">
        <svg class="ic sm"><use href="#s-plus" /></svg><span v-if="!attached.length">Add character</span>
      </button>
    </div>

    <PickDialog
      :open="open"
      title="Characters"
      :items="cards"
      empty="No characters yet"
      search-placeholder="Search characters"
      @toggle="onToggle"
      @close="close"
    >
      <template v-if="allowCreate" #actions>
        <button type="button" class="btn btn-secondary" @click="create">
          <svg class="ic"><use href="#s-plus" /></svg> {{ createLabel }}
        </button>
      </template>
    </PickDialog>
  </div>
</template>

<style scoped>
.char-picker {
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
  overflow: hidden;
}

.chip.adhoc {
  border-style: dashed;
}

.chip-main {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.2rem 0.2667rem 0.2rem 0.2rem;
  background: none;
  border: none;
  color: var(--text);
  cursor: pointer;
  font: inherit;
}

.chip img,
.avatar-blank {
  width: 1.4667rem;
  height: 1.4667rem;
  border-radius: 50%;
  object-fit: cover;
  flex-shrink: 0;
  display: inline-grid;
  place-items: center;
  font-size: 0.7333rem;
  background: var(--surface);
}

.add {
  display: inline-flex;
  align-items: center;
  gap: 0.2667rem;
  padding: 0.2667rem 0.6667rem;
  border-radius: 66.6rem;
  border: 1px dashed var(--border);
  background: none;
  color: var(--text2);
  cursor: pointer;
  font-size: 0.8rem;
}

.add:hover {
  color: var(--text);
  border-color: var(--accent);
}
</style>
