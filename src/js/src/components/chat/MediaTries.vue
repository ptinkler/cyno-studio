<script setup lang="ts">
import type { MediaCard } from '../../composables/chatConversationsApi'
import { chatMediaPreviewUrl } from '../../composables/chatFilesApi'
import type { Try } from '../../utils/mediaVersions'
import type { cardSpecs } from '../../utils/cardSpecs'
import MediaPending from './MediaPending.vue'

// A picture the chat model tried again: every try side by side, so none is missed, until the user keeps one (it
// becomes the card's picture; the others stay behind its ‹ › arrows).
defineProps<{
  tries: readonly Try[]
  convId: string
  /** Not mid-reply. */
  canPick: boolean
  specs: ReturnType<typeof cardSpecs>
  createdAt: string | null | undefined
}>()
const emit = defineEmits<{ open: [card: MediaCard]; pick: [index: number] }>()
</script>

<template>
  <div class="tries" role="group" aria-label="Pick a picture">
    <figure v-for="(t, n) in tries" :key="t.index">
      <img
        v-if="t.card.file"
        :src="chatMediaPreviewUrl(convId, t.card.file)"
        :alt="`Try ${String(n + 1)}`"
        loading="lazy"
        decoding="async"
        @click="emit('open', t.card)"
      />
      <MediaPending v-else :item="t.card" :specs="specs" :created-at="createdAt" />
      <figcaption>
        <span>Try {{ n + 1 }}<template v-if="t.live && t.card.file"> · used unless you pick</template></span>
        <button v-if="t.card.file" class="btn" :disabled="!canPick" @click="emit('pick', t.index)">Keep this</button>
      </figcaption>
    </figure>
  </div>
</template>

<style scoped>
.tries {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(14rem, 100%), 1fr));
  gap: 0.8rem;
  width: min(56rem, 100%);
}
figure {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  min-width: 0;
  margin: 0;
}
img {
  display: block;
  width: 100%;
  max-height: var(--media-max-h, 30.6667rem);
  object-fit: contain;
  border-radius: var(--r-lg);
  cursor: zoom-in;
}
figcaption {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5333rem;
  color: var(--smuted);
  font-size: 0.8rem;
}
</style>
