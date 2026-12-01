<script setup lang="ts">
import MediaLibrary from '../media/MediaLibrary.vue'
import PageBar from './PageBar.vue'
import type { GenerationItem, ImagePick } from '../../composables/studioTypes'

// The Media page: the whole library
withDefaults(defineProps<{ theme?: string | undefined }>(), { theme: '' })
defineEmits<{
  close: []
  'use-image': [pick: ImagePick]
  'open-thread': [id: string]
  'make-character': [item: GenerationItem]
}>()
</script>

<template>
  <div class="media">
    <PageBar @back="$emit('close')">
      <template #title>Media library</template>
    </PageBar>
    <MediaLibrary
      remember-tab="media.tab"
      :theme="theme"
      @use-image="$emit('use-image', $event)"
      @open-thread="$emit('open-thread', $event)"
      @make-character="$emit('make-character', $event)"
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
</style>
