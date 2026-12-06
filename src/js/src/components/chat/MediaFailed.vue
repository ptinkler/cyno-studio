<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { inject } from 'vue'
import { chatModelsKey } from '../../injection'
import type { MediaCard } from '../../composables/chatConversationsApi'
import { stepFrom } from '../../utils/mediaVersions'
import ModelPicker from './ModelPicker.vue'
import MediaVersionNav from './MediaVersionNav.vue'
import { modelKindOf } from '../../utils/chatMedia'

// A picture, video or audio that failed: why, and the ways on (nothing retries by itself: the user picks). Back to
// the version before, try again, again with new words, with another model, see the request, or hide this attempt.
const props = defineProps<{
  item: MediaCard
  /** The ‹ › arrows are usable (not mid-reply). */
  canSwitch: boolean
  /** The reply is still coming: no actions yet. */
  streaming: boolean
}>()
const emit = defineEmits<{
  version: [index: number]
  hide: [pick: { index: number; hidden: boolean }]
  /** Try again: with this model, or (null) the same one. */
  retry: [model: string | null]
  reword: []
  request: []
  dismiss: []
}>()

const KIND_LABEL: Readonly<Record<string, string>> = {
  image: 'Image',
  video: 'Video',
  audio: 'Audio',
  transcript: 'Transcript',
}
const chatModels = inject(chatModelsKey, { text: [], image: [], video: [], audio: [] })
const back = (): number | null => stepFrom(props.item, -1, false)
</script>

<template>
  <div class="media-error">
    <strong>
      {{ KIND_LABEL[item.kind] || 'Video' }}
      {{ item.moderated ? 'blocked by moderation' : 'failed' }}
    </strong>
    <span>{{ item.error || 'Unknown error' }}</span>
    <div v-if="item.source === 'generated' && item.prompt && !streaming" class="error-actions">
      <button
        v-if="back() !== null && canSwitch"
        v-tip="'Back to the previous version'"
        class="iconbtn"
        aria-label="Back to the previous version"
        @click="emit('version', back() ?? 0)"
      >
        <svg class="ic"><use href="#s-chevL" /></svg>
      </button>
      <button v-tip="'Try again'" class="iconbtn" aria-label="Try again" @click="emit('retry', null)">
        <svg class="ic"><use href="#s-refresh" /></svg>
      </button>
      <button
        v-tip="'Try again with a new prompt'"
        class="iconbtn"
        aria-label="Try again with a new prompt"
        @click="emit('reword')"
      >
        <svg class="ic"><use href="#s-pencil" /></svg>
      </button>
      <ModelPicker
        :model-value="''"
        :models="chatModels[modelKindOf(item.kind)]"
        :kind="modelKindOf(item.kind)"
        :label="KIND_LABEL[item.kind] || 'Video'"
        :allow-none="false"
        trigger-text="Try another model"
        trigger-icon="#s-spark"
        @update:model-value="model => model && emit('retry', model)"
      />
      <button
        v-if="item.request"
        v-tip="'View request'"
        class="iconbtn"
        aria-label="View request"
        @click="emit('request')"
      >
        <svg class="ic"><use href="#s-code" /></svg>
      </button>
      <button
        v-if="canSwitch"
        v-tip="'Hide this failed attempt (kept: the arrows can show it again)'"
        class="iconbtn"
        aria-label="Dismiss"
        @click="emit('dismiss')"
      >
        <svg class="ic"><use href="#s-close" /></svg>
      </button>
    </div>
    <div class="error-nav">
      <MediaVersionNav
        :item="item"
        :can-switch="canSwitch"
        @step="index => emit('version', index)"
        @hide="pick => emit('hide', pick)"
      />
    </div>
  </div>
</template>

<style scoped>
.media-error {
  position: relative;
  width: min(28rem, 100vw - 4rem);
  display: flex;
  flex-direction: column;
  gap: 0.2667rem;
  padding: 0.8rem 0.9333rem 0.5333rem;
  border-radius: var(--r-lg);
  font-size: 0.82rem;
  color: var(--sdanger);
  background: var(--sdanger-soft);
}
.media-error span {
  color: var(--smuted);
  word-break: break-word;
}
.error-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.1333rem;
  margin: 0.4rem -0.4rem 0;
}
.error-nav {
  position: absolute;
  top: 0.5333rem;
  right: 0.5333rem;
}
</style>
