<script setup lang="ts">
import type { ConversationSummary } from '../../composables/chatConversationsApi'
import SidebarThreadRow from './SidebarThreadRow.vue'

withDefaults(
  defineProps<{
    thread: ConversationSummary
    /** The thread open in the centre pane. */
    active?: boolean | undefined
    renaming?: boolean | undefined
    /** Indented, as under a space folder or in Recent. */
    small?: boolean | undefined
    /** Can be dragged onto a space folder. */
    draggable?: boolean | undefined
    /** The pinned list: always shows "Unpin". */
    alwaysPinned?: boolean | undefined
  }>(),
  { active: false, renaming: false, small: false, draggable: false, alwaysPinned: false },
)
defineEmits<{
  open: []
  pin: []
  'start-rename': []
  'commit-rename': []
  'cancel-rename': []
  delete: []
  dragstart: []
}>()
const renameText = defineModel<string>('renameText', { default: '' })
</script>

<template>
  <div class="nrow" :class="{ sm: small, active }" :draggable="draggable || undefined" @dragstart="$emit('dragstart')">
    <SidebarThreadRow
      v-model:rename-text="renameText"
      :thread="thread"
      :renaming="renaming"
      :pinned="thread.pinned"
      :always-pinned="alwaysPinned"
      @open="$emit('open')"
      @pin="$emit('pin')"
      @start-rename="$emit('start-rename')"
      @commit-rename="$emit('commit-rename')"
      @cancel-rename="$emit('cancel-rename')"
      @delete="$emit('delete')"
    />
  </div>
</template>
