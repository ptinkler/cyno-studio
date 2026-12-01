<script setup lang="ts">
import { vTip } from '../../directives/tip'
import type { ConversationSummary } from '../../composables/chatConversationsApi'
import { ago } from '../../utils/ago'
import { typedValue, vFocusSelect } from '../../utils/focusSelect'

withDefaults(
  defineProps<{
    thread: ConversationSummary
    renaming?: boolean | undefined
    renameText?: string | undefined
    /** The pinned list shows "Unpin" and is always lit; elsewhere it toggles. */
    pinned?: boolean | undefined
    alwaysPinned?: boolean | undefined
    /** The thread's newest picture (a preview URL), shown in place of its icon. */
    thumb?: string | undefined
  }>(),
  { renaming: false, renameText: '', pinned: false, alwaysPinned: false, thumb: '' },
)
const emit = defineEmits<{
  open: []
  pin: []
  'start-rename': []
  'commit-rename': []
  'cancel-rename': []
  delete: []
  'update:renameText': [text: string]
}>()

// Icon per thread kind, where it has no picture yet: the grid (as on "New gallery") vs the chat bubble.
const threadIcon = (thread: ConversationSummary): string => (thread.kind === 'gallery' ? '#s-grid' : '#s-chat')
</script>

<template>
  <input
    v-if="renaming"
    v-focus-select
    class="nrename"
    :value="renameText"
    @input="emit('update:renameText', typedValue($event))"
    @keydown.enter.prevent="emit('commit-rename')"
    @keydown.esc="emit('cancel-rename')"
    @blur="emit('cancel-rename')"
  />
  <a v-else class="nitem" :href="`/${thread.id}`" @click.prevent="emit('open')">
    <span class="nthumb"
      ><img v-if="thumb" :src="thumb" alt="" loading="lazy" /><svg v-else class="ic">
        <use :href="threadIcon(thread)" /></svg
    ></span>
    <span class="ntext"
      ><span class="lbl">{{ thread.title || 'Untitled' }}</span
      ><span class="when">{{ thread.kind === 'gallery' ? 'Gallery · ' : '' }}{{ ago(thread.updated_at) }}</span></span
    >
  </a>
  <div class="nactions">
    <template v-if="renaming">
      <button
        v-tip="'Confirm rename'"
        class="iconbtn sm nact"
        aria-label="Confirm rename"
        @mousedown.prevent
        @click="emit('commit-rename')"
      >
        <svg class="ic sm"><use href="#s-check" /></svg>
      </button>
      <button
        v-tip="'Cancel rename'"
        class="iconbtn sm nact"
        aria-label="Cancel rename"
        @mousedown.prevent
        @click="emit('cancel-rename')"
      >
        <svg class="ic sm"><use href="#s-close" /></svg>
      </button>
    </template>
    <template v-else>
      <button v-tip="'Rename'" class="iconbtn sm nact" aria-label="Rename" @click.stop="emit('start-rename')">
        <svg class="ic sm"><use href="#s-pencil" /></svg>
      </button>
      <button
        v-tip="alwaysPinned || pinned ? 'Unpin' : 'Pin'"
        class="iconbtn sm nact"
        :class="{ on: alwaysPinned || pinned }"
        :aria-label="alwaysPinned || pinned ? 'Unpin chat' : 'Pin chat'"
        :aria-pressed="alwaysPinned || pinned"
        @click.stop="emit('pin')"
      >
        <svg class="ic sm"><use href="#s-pin" /></svg>
      </button>
      <button v-tip="'Delete'" class="iconbtn sm nact danger" aria-label="Delete chat" @click.stop="emit('delete')">
        <svg class="ic sm"><use href="#s-trash" /></svg>
      </button>
    </template>
  </div>
</template>

<style scoped>
.nitem {
  display: flex;
  align-items: center;
  gap: 0.6667rem;
  flex: 1;
  min-width: 0;
  padding: 0.3333rem 0.4667rem;
  color: var(--smuted);
  background: none;
  border: none;
  cursor: pointer;
  text-decoration: none;
}
/* The newest picture, or the kind's icon on a tile of the same size */
.nthumb {
  flex-shrink: 0;
  width: 2.4rem;
  height: 2.4rem;
  display: grid;
  place-items: center;
  border-radius: 0.5333rem;
  background: var(--spanel2);
  overflow: hidden;
}
.nthumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.nthumb .ic {
  color: var(--sfaint);
}
.ntext {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  line-height: 1.3;
}
.ntext .lbl,
.ntext .when {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ntext .lbl {
  color: var(--sfg);
  font-size: 0.9rem;
}
.ntext .when {
  color: var(--sfaint);
  font-size: 0.75rem;
}
.nrename {
  flex: 1;
  min-width: 0;
  margin: 0.2rem 0.4rem;
  padding: 0.4rem 0.5333rem;
  border: 1px solid var(--saccent);
  border-radius: 0.4667rem;
  background: var(--spanel2, var(--sbg2));
  color: var(--sfg);
  outline: none;
  font: inherit;
}
</style>
