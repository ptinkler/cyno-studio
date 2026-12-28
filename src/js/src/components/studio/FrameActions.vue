<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import type { ImagePick } from '../../composables/studioTypes'

// A frame saved from the viewer's video: a picture with the same ways on as any other (Edit, Animate, Chat, Character),
// and a download. It is uploaded only when it's used.
const props = defineProps<{ frame: File }>()
const emit = defineEmits<{
  use: [pick: ImagePick]
  clear: []
}>()

const preview = computed(() => URL.createObjectURL(props.frame))
watch(preview, (_, old) => {
  URL.revokeObjectURL(old)
})
onBeforeUnmount(() => {
  URL.revokeObjectURL(preview.value)
})

const use = (mode: ImagePick['mode']): void => {
  emit('use', { frame: props.frame, mode })
}
</script>

<template>
  <div class="frame-actions">
    <div class="fa-head">
      <img :src="preview" alt="Saved frame" />
      <span class="fa-name">{{ frame.name }}</span>
      <a class="iconbtn" :href="preview" :download="frame.name" aria-label="Download frame">
        <svg class="ic"><use href="#s-download" /></svg>
      </a>
      <button class="iconbtn" aria-label="Discard frame" @click="emit('clear')">
        <svg class="ic"><use href="#s-close" /></svg>
      </button>
    </div>
    <div class="fa-grid">
      <button class="btn" @click="use('image')">
        <svg class="ic"><use href="#s-image" /></svg>Edit
      </button>
      <button class="btn" @click="use('video')">
        <svg class="ic"><use href="#s-film" /></svg>Animate
      </button>
      <button class="btn" @click="use('auto')">
        <svg class="ic"><use href="#s-chat" /></svg>Chat
      </button>
      <button class="btn" @click="use('character')">
        <svg class="ic"><use href="#s-user" /></svg>Character
      </button>
    </div>
  </div>
</template>

<style scoped>
.frame-actions {
  display: flex;
  flex-direction: column;
  gap: 0.5333rem;
}
.fa-head {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
  min-width: 0;
}
.fa-head img {
  width: 3.2rem;
  height: 2.1333rem;
  object-fit: cover;
  border-radius: var(--r);
  background: #000;
}
.fa-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.4rem;
}
.fa-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.8rem;
  color: var(--smuted);
}
</style>
