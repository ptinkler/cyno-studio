<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { ref, onMounted, onBeforeUnmount } from 'vue'
import type { MediaCard } from '../../composables/chatConversationsApi'

// A picture, video or audio still being made: a shimmer, what it is, how long a video or audio has run, its settings
const props = defineProps<{
  item: MediaCard
  /** The settings it was asked for, as words. */
  specs: readonly string[]
  /** When the reply started (the clock counts from it). */
  createdAt: string | null | undefined
}>()

const TICK_MS = 1000
const SECONDS_PER_MINUTE = 60
const now = ref(Date.now())
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  timer = setInterval(() => {
    now.value = Date.now()
  }, TICK_MS)
})
onBeforeUnmount(() => {
  clearInterval(timer)
})

function elapsed(): string {
  const created = Date.parse(props.createdAt ?? '')
  const start = Number.isNaN(created) ? now.value : created
  const seconds = Math.max(0, Math.floor((now.value - start) / TICK_MS))
  return `${String(Math.floor(seconds / SECONDS_PER_MINUTE))}:${String(seconds % SECONDS_PER_MINUTE).padStart(2, '0')}`
}
</script>

<template>
  <div class="media-pending" :class="item.kind">
    <div class="shimmer"></div>
    <div class="pending-label">
      <div class="spinner"></div>
      <span v-if="item.kind === 'image'">Creating image…</span>
      <span v-else-if="item.kind === 'audio'">Composing audio… {{ elapsed() }}</span>
      <span v-else>Rendering video… {{ elapsed() }}</span>
    </div>
    <div v-if="specs.length" class="pending-specs">{{ specs.join(' · ') }}</div>
    <div v-if="item.prompt" v-tip="item.prompt" class="pending-prompt">{{ item.prompt }}</div>
  </div>
</template>

<style scoped>
.media-pending {
  position: relative;
  width: min(28rem, 100vw - 4rem);
  border-radius: var(--r-lg);
  border: 1px solid var(--sborder);
  aspect-ratio: 16 / 10;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.6667rem;
  padding: 1.0667rem;
  overflow: hidden;
}
.media-pending.image {
  aspect-ratio: 1;
}
.shimmer {
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, transparent 30%, var(--saccent-soft) 50%, transparent 70%);
  background-size: 200% 100%;
  animation: shimmer 1.8s linear infinite;
}
@keyframes shimmer {
  from {
    background-position: 200% 0;
  }
  to {
    background-position: -200% 0;
  }
}
.pending-label {
  position: relative;
  display: flex;
  align-items: center;
  gap: 0.5333rem;
  font-size: 0.85rem;
}
.pending-specs {
  position: relative;
  font-size: 0.8rem;
  color: var(--saccent);
}
.pending-prompt {
  position: relative;
  font-size: 0.8rem;
  color: var(--smuted);
  text-align: center;
  max-width: 90%;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
