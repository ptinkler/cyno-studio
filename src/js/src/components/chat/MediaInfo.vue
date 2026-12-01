<script setup lang="ts">
import { vTip } from '../../directives/tip'
import type { MediaCard } from '../../composables/chatConversationsApi'
import { useCopy } from '../../composables/useClipboard'
import { useDropdown } from '../../composables/useDropdown'
import type { CardParams } from '../../utils/cardSpecs'
import MediaMadeWith from './MediaMadeWith.vue'

// ⓘ on a picture or video: how it was made (model, settings, references, cost), its prompt, and the request
defineProps<{
  item: MediaCard
  convId: string
  params: CardParams
  specs: readonly string[]
  /** The prompt's earlier wording this was made from, when it was. */
  earlier: string | null
}>()
const emit = defineEmits<{ request: [] }>()

const { open, root, toggle, close } = useDropdown()
const { copiedKey, copy } = useCopy()
function viewRequest(): void {
  close()
  emit('request')
}
</script>

<template>
  <div ref="root" class="media-info" @click.stop>
    <button
      v-tip="'How it was made'"
      class="overlaybtn"
      :class="{ on: open }"
      aria-label="How it was made"
      :aria-expanded="open"
      @click="toggle"
    >
      <svg class="ic"><use href="#s-info" /></svg>
    </button>
    <div v-if="open" class="info-pop" role="dialog" aria-label="How it was made">
      <MediaMadeWith :item="item" :conv-id="convId" :params="params" :specs="specs" />
      <p v-if="earlier !== null" class="earlier">
        <svg class="ic sm"><use href="#s-clock" /></svg>From an earlier wording of the prompt
      </p>
      <p v-if="item.prompt" class="prompt">{{ item.prompt }}</p>
      <div class="info-actions">
        <button
          v-if="item.prompt"
          v-tip="'Copy prompt'"
          class="iconbtn"
          :class="{ on: copiedKey === 'prompt' }"
          aria-label="Copy prompt"
          @click="copy(item.prompt, 'prompt')"
        >
          <svg class="ic"><use :href="copiedKey === 'prompt' ? '#s-check' : '#s-copy'" /></svg>
        </button>
        <button
          v-if="item.request"
          v-tip="'View request'"
          class="iconbtn"
          aria-label="View request"
          @click="viewRequest"
        >
          <svg class="ic"><use href="#s-code" /></svg>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.media-info {
  position: relative;
}
.info-pop {
  position: absolute;
  top: calc(100% + 0.4rem);
  right: 0;
  z-index: var(--z-popover);
  width: min(22rem, 80vw);
  display: flex;
  flex-direction: column;
  gap: 0.5333rem;
  padding: 0.8rem 0.9333rem 0.5333rem;
  background: var(--spanel2);
  border: 1px solid var(--sborder);
  border-radius: var(--r-lg);
  box-shadow: var(--shadow-pop);
  color: var(--sfg);
  font-size: 0.8667rem;
  cursor: default;
}
/* The caption's layout grows to fill a row; here it sits in a column */
.info-pop :deep(.foot-info) {
  flex: none;
  min-height: 0;
}
.prompt,
.earlier {
  margin: 0;
  line-height: 1.45;
  max-height: 10rem;
  overflow-y: auto;
  overflow-wrap: anywhere;
}
.earlier {
  display: flex;
  gap: 0.4rem;
  color: var(--smuted);
}
.info-actions {
  display: flex;
  gap: 0.2667rem;
  margin: 0 -0.4rem;
}
.iconbtn.on {
  color: var(--ssuccess);
}
</style>
