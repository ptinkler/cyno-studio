<script setup lang="ts">
// A finished speech-to-text card's words. The card's Download button saves them as .srt (with the timings).
defineProps<{ text: string | null | undefined }>()
</script>

<template>
  <div class="transcript">
    <p v-if="text" class="words">{{ text }}</p>
    <p v-else class="words none">No words in the transcript</p>
  </div>
</template>

<style scoped>
.transcript {
  max-height: 20rem;
  overflow-y: auto;
}
.words {
  margin: 0;
  white-space: pre-wrap;
  font-size: 0.8667rem;
  line-height: 1.5;
  color: var(--stext);
}
.none {
  color: var(--smuted);
}
</style>
