<script setup lang="ts">
import type { MediaTab } from '../../composables/useMediaBrowser'

import { computed } from 'vue'

// Pictures | Videos | Sound, each with how many the library holds; `kinds` narrows them to what a place takes
const props = withDefaults(
  defineProps<{ counts: Readonly<Record<MediaTab, number>>; kinds?: readonly MediaTab[] | undefined }>(),
  { kinds: () => ['image', 'video', 'audio'] },
)
const tab = defineModel<MediaTab>({ required: true })
const ALL = [
  { id: 'image', label: 'Pictures' },
  { id: 'video', label: 'Videos' },
  { id: 'audio', label: 'Sound' },
] as const
const TABS = computed(() => ALL.filter(t => props.kinds.includes(t.id)))
</script>

<template>
  <div class="seg tabs" role="tablist" aria-label="Pictures, videos or sound">
    <button
      v-for="t in TABS"
      :key="t.id"
      role="tab"
      :class="{ on: tab === t.id }"
      :aria-selected="tab === t.id"
      @click="tab = t.id"
    >
      {{ t.label }} <span class="npill tabn">{{ counts[t.id] }}</span>
    </button>
  </div>
</template>
