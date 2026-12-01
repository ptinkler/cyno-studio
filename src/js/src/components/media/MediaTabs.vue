<script setup lang="ts">
import type { MediaTab } from '../../composables/useMediaBrowser'

// Pictures | Videos, each with how many the library holds
defineProps<{ counts: Readonly<Record<MediaTab, number>> }>()
const tab = defineModel<MediaTab>({ required: true })
const TABS = [
  { id: 'image', label: 'Pictures' },
  { id: 'video', label: 'Videos' },
] as const
</script>

<template>
  <div class="seg tabs" role="tablist" aria-label="Pictures or videos">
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
