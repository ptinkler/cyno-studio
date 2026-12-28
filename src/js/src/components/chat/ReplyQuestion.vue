<script setup lang="ts">
import { ref } from 'vue'
import type { Question } from '../../composables/chatConversationsApi'
import { chatMediaPreviewUrl } from '../../composables/chatFilesApi'

// The answers a reply's question offers: click one to send it, or type another in the composer.
defineProps<{
  options: Question['options']
  convId: string
  /** Nothing has been sent since. */
  canAnswer: boolean
}>()
const emit = defineEmits<{ answer: [text: string] }>()

// A picture deleted since leaves its option's words
const gone = ref(new Set<string>())
</script>

<template>
  <div class="options" role="group" aria-label="Answers">
    <button
      v-for="(o, i) in options"
      :key="i"
      class="btn"
      :class="{ pictured: o.file && !gone.has(o.file) }"
      :disabled="!canAnswer"
      @click="emit('answer', o.label)"
    >
      <img
        v-if="o.file && !gone.has(o.file)"
        :src="chatMediaPreviewUrl(convId, o.file)"
        alt=""
        decoding="async"
        @error="gone.add(o.file)"
      />
      <span>{{ o.label }}</span>
    </button>
  </div>
</template>

<style scoped>
.options {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.5333rem;
  margin: 0.5333rem 0;
}
.btn {
  max-width: 100%;
  height: auto;
  white-space: normal;
  text-align: left;
}
.pictured {
  flex-direction: column;
  align-items: stretch;
  width: 14rem;
  padding: 0.4rem;
}
img {
  width: 100%;
  height: 12rem;
  object-fit: contain;
  border-radius: var(--r-md);
}
</style>
