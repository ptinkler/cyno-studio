<script setup lang="ts">
import type { MediaFilterState } from '../../composables/useMedia'

// Filter bar for the media library: v-model:filters is useMediaFilters' state
// `here`: offer "This chat" (the chat the picker was opened from) as a where-from choice
const props = withDefaults(defineProps<{ showKind?: boolean; here?: boolean }>(), { showKind: true, here: false })
const filters = defineModel<MediaFilterState>('filters', { required: true })

type Choice = readonly [value: string, label: string]

const KINDS: readonly Choice[] = [
  ['all', 'All'],
  ['image', 'Images'],
  ['video', 'Videos'],
]
const SOURCES: readonly Choice[] = [
  ['all', 'Any source'],
  ['upload', 'Uploads'],
  ['generated', 'Creations'],
]
const HERE: Choice = ['here', 'This chat']
const ORIGINS: readonly Choice[] = [
  ['all', 'Everywhere'],
  ['library', 'Library'],
  ['chat', 'Chats'],
  ['orphan', 'Orphaned'],
]
</script>

<template>
  <div class="media-filters">
    <div v-if="showKind" class="seg">
      <button
        v-for="[v, l] in KINDS"
        :key="v"
        type="button"
        :class="{ on: filters.kind === v }"
        @click="filters.kind = v"
      >
        {{ l }}
      </button>
    </div>
    <select v-model="filters.source" aria-label="Source">
      <option v-for="[v, l] in SOURCES" :key="v" :value="v">{{ l }}</option>
    </select>
    <select v-model="filters.origin" aria-label="Where from">
      <option v-for="[v, l] in props.here ? [HERE, ...ORIGINS] : ORIGINS" :key="v" :value="v">{{ l }}</option>
    </select>
    <input v-model="filters.q" type="search" placeholder="Search prompts, projects, chats…" aria-label="Search" />
  </div>
</template>

<style scoped>
.media-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5333rem;
  align-items: center;
}

select,
input {
  padding: 0.3333rem 0.6rem;
  font-size: 0.8333rem;
}

input {
  flex: 1;
  min-width: 10.6667rem;
}
</style>
