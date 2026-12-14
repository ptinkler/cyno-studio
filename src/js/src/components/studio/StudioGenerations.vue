<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { MediaCard } from '../../composables/chatConversationsApi'
import type { GenerationItem, ImagePick, UiMessage } from '../../composables/studioTypes'
import MediaLibrary from '../media/MediaLibrary.vue'

// A thread's gallery: the media library with this chat fixed and opened on what it generated (uploads are one filter away), so it has the Media page's toolbar, tiles and viewer.
// Generations still running or failed (not files yet) come from the chat's messages and sit first; when one
// finishes, the library is asked again.
const props = withDefaults(
  defineProps<{
    messages?: readonly UiMessage[] | undefined
    convId?: string | undefined
    favouriteWith?: ((item: GenerationItem, next: boolean) => Promise<void>) | undefined
    theme?: string | undefined
  }>(),
  { messages: () => [], convId: '', favouriteWith: undefined, theme: '' },
)
defineEmits<{
  'use-image': [pick: ImagePick]
  'use-settings': [item: GenerationItem]
  regenerate: [item: GenerationItem]
  delete: [item: GenerationItem]
  'open-thread': [id: string]
  'make-character': [item: GenerationItem]
  changed: []
}>()

const isGeneration = (item: MediaCard): boolean =>
  (item.kind === 'image' || item.kind === 'video') && item.source === 'generated'

const live = computed<GenerationItem[]>(() =>
  props.messages
    .flatMap(m =>
      m.media
        .filter(i => isGeneration(i) && (i.status === 'pending' || i.status === 'error'))
        .map(i => ({
          ...i,
          message_id: typeof m.id === 'number' ? m.id : null,
          conversation_id: props.convId,
          model: i.model ?? m.model,
          cost: m.cost,
          created_at: m.created_at,
        })),
    )
    .reverse(),
)

// Each finished file, so a new one (or one gone) asks the library again
const library = ref<{ refresh: () => Promise<void> } | null>(null)
const finished = computed(() =>
  props.messages
    .flatMap(m => m.media.filter(i => isGeneration(i) && i.status !== 'pending' && i.status !== 'error'))
    .map(i => `${i.id}:${i.file ?? ''}`)
    .join(','),
)
watch(finished, () => void library.value?.refresh())
</script>

<template>
  <MediaLibrary
    v-if="convId"
    :key="convId"
    ref="library"
    :scope="{ chat: convId }"
    :start="{ source: 'generated' }"
    :live="live"
    manage
    :favourite-with="favouriteWith"
    empty-text="Nothing made in this thread yet."
    :theme="theme"
    @use-image="$emit('use-image', $event)"
    @use-settings="$emit('use-settings', $event)"
    @regenerate="$emit('regenerate', $event)"
    @delete="$emit('delete', $event)"
    @open-thread="$emit('open-thread', $event)"
    @make-character="$emit('make-character', $event)"
    @changed="$emit('changed')"
  />
  <div v-else class="empty">Nothing made in this thread yet.</div>
</template>
