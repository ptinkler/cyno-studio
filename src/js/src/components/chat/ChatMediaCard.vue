<script setup lang="ts">
import { vRatio } from '../../directives/ratio'
import { vTip } from '../../directives/tip'
import { ref, computed, inject } from 'vue'
import { chatModelsKey } from '../../injection'
import type { MediaCard } from '../../composables/chatConversationsApi'
import { chatMediaPreviewUrl, chatMediaUrl } from '../../composables/chatFilesApi'
import type { GenerationItem, ImagePick, RegenerateRequest, UiMessage } from '../../composables/studioTypes'
import { useRedoBox } from '../../composables/useRedoBox'
import { bigView } from '../../utils/chatMedia'
import { afterHiding, earlierWording, shownIndex, triesOf } from '../../utils/mediaVersions'
import { cardParams, cardSpecs } from '../../utils/cardSpecs'
import MediaInfo from './MediaInfo.vue'
import MediaVersionNav from './MediaVersionNav.vue'
import MediaTries from './MediaTries.vue'
import MediaPending from './MediaPending.vue'
import MediaFailed from './MediaFailed.vue'
import TranscriptView from './TranscriptView.vue'
import MediaPlayer from '../mediaPlayerLazy'
import { useCopy } from '../../composables/useClipboard'
import PromptBox from './PromptBox.vue'
import RedoOptions from './RedoOptions.vue'
import RequestDialog from './RequestDialog.vue'

const props = withDefaults(
  defineProps<{
    /** One of the reply's media items. */
    item: MediaCard
    /** The reply holding it. */
    message: UiMessage
    convId: string
    /** The ‹ › arrows are usable (not mid-reply). */
    canSwitch?: boolean | undefined
    /** The wording the prompt has now, and all its wordings (to say when this was made from an earlier one). */
    promptVersion?: number | null | undefined
    promptHistory?: readonly string[] | undefined
  }>(),
  { canSwitch: false, promptVersion: null, promptHistory: () => [] },
)
const emit = defineEmits<{
  'open-media': [item: GenerationItem]
  'media-version': [pick: { mediaId: string; index: number }]
  /** Hide (or show again) one version; `then` is the version to show next, when the one showing went. */
  'media-hide': [pick: { mediaId: string; index: number; hidden: boolean; then: number | null }]
  'use-image': [pick: ImagePick]
  regenerate: [request: RegenerateRequest]
}>()

// Model catalogues, provided by ChatView: what the Redo box can remake a card at
const chatModels = inject(chatModelsKey, { text: [], image: [], video: [], audio: [] })

// The settings this item was made with (see utils/cardSpecs)
const params = computed(() => cardParams(props.item.params))
const specs = computed(() => cardSpecs(props.item.kind, params.value))
const tries = computed(() => triesOf(props.item))

const loop = ref(true) // a chat's clips loop, as short generations are meant to be watched
const mediaUrl = (item: MediaCard): string => chatMediaUrl(props.convId, item.file ?? '')
// What's shown in the chat: a scaled-down copy (a big chat's full images add up)
const mediaPreview = (item: MediaCard): string => chatMediaPreviewUrl(props.convId, item.file ?? '')

const big = (item: MediaCard): GenerationItem => bigView(item, props.message, props.convId)

const canRemake = (item: MediaCard): boolean =>
  item.status === 'done' && item.source === 'generated' && !!item.prompt && props.message.status !== 'streaming'

// A card's versions (failed attempts too): the bar on the picture steps through them; the one showing is the real
// one, what the chat sends as context and references from then on
const NOUN: Record<MediaCard['kind'], string> = {
  image: 'picture',
  video: 'video',
  audio: 'audio',
  transcript: 'transcript',
}
const { copiedKey, copy } = useCopy()
function dismiss(item: MediaCard): void {
  emit('media-hide', { mediaId: item.id, index: shownIndex(item), hidden: true, then: afterHiding(item) })
}
// Made from an earlier wording of the prompt than the one it has now
const fromEarlier = (item: MediaCard): string | null =>
  earlierWording(item.prompt_version, props.promptVersion, props.promptHistory)

const { promptBox, openPrompt, switchSide, canChange, choicesFor, refLimit, submitPrompt } = useRedoBox(
  chatModels,
  request => {
    emit('regenerate', request)
  },
)

// The media item whose provider request and response are open (RequestDialog)
const requestItem = ref<MediaCard | null>(null)
</script>

<template>
  <div class="media-item" :class="[item.kind, { failed: item.status === 'error', wide: tries.length }]">
    <MediaTries
      v-if="tries.length"
      :tries="tries"
      :conv-id="convId"
      :can-pick="canSwitch"
      :specs="specs"
      :created-at="message.created_at"
      @open="card => emit('open-media', big(card))"
      @pick="index => emit('media-version', { mediaId: item.id, index })"
    />

    <div v-else-if="item.status === 'done' && item.file" v-ratio class="frame">
      <img
        v-if="item.kind === 'image'"
        :src="mediaPreview(item)"
        :alt="item.prompt || 'generated image'"
        loading="lazy"
        decoding="async"
        @click="emit('open-media', big(item))"
      />
      <MediaPlayer v-else-if="item.kind === 'audio'" :src="mediaUrl(item)" kind="audio" class="media-audio" />
      <TranscriptView v-else-if="item.kind === 'transcript'" :text="item.text" />
      <MediaPlayer v-else v-model:loop="loop" :src="mediaUrl(item)" />
      <div class="top-left">
        <MediaVersionNav
          :item="item"
          :can-switch="canSwitch"
          @step="index => emit('media-version', { mediaId: item.id, index })"
          @hide="pick => emit('media-hide', { mediaId: item.id, ...pick, then: null })"
        />
        <span
          v-if="fromEarlier(item) !== null"
          v-tip="`Made from an earlier wording of the prompt: ${fromEarlier(item)}`"
          class="earlier-badge"
          aria-label="Made from an earlier wording of the prompt"
          ><svg class="ic sm"><use href="#s-clock" /></svg
        ></span>
      </div>
      <div class="media-tools">
        <button
          v-if="canRemake(item)"
          v-tip="`Redo ${NOUN[item.kind]}`"
          class="overlaybtn"
          :aria-label="`Redo ${NOUN[item.kind]}`"
          @click.stop="openPrompt(item)"
        >
          <svg class="ic"><use href="#s-refresh" /></svg>
        </button>
        <template v-if="item.kind === 'image'">
          <button
            v-tip="'Use in Image mode'"
            class="overlaybtn"
            aria-label="Use in Image mode"
            @click.stop="emit('use-image', { file: item.file, mode: 'image' })"
          >
            <svg class="ic"><use href="#s-image" /></svg>
          </button>
          <button
            v-tip="'Use in Video mode'"
            class="overlaybtn"
            aria-label="Use in Video mode"
            @click.stop="emit('use-image', { file: item.file, mode: 'video' })"
          >
            <svg class="ic"><use href="#s-film" /></svg>
          </button>
        </template>
        <button
          v-if="item.kind === 'transcript' && item.text"
          v-tip="'Copy the text'"
          class="overlaybtn"
          :class="{ on: copiedKey === 'transcript' }"
          aria-label="Copy the text"
          @click.stop="copy(item.text, 'transcript')"
        >
          <svg class="ic"><use :href="copiedKey === 'transcript' ? '#s-check' : '#s-copy'" /></svg>
        </button>
        <a
          v-tip="item.kind === 'transcript' ? 'Download subtitles (.srt)' : 'Download'"
          :href="mediaUrl(item)"
          :download="item.file"
          class="overlaybtn"
          aria-label="Download"
          @click.stop
        >
          <svg class="ic"><use href="#s-download" /></svg>
        </a>
        <MediaInfo
          v-if="item.model || item.prompt"
          :item="item"
          :conv-id="convId"
          :params="params"
          :specs="specs"
          :earlier="fromEarlier(item)"
          @request="requestItem = item"
        />
      </div>
    </div>

    <MediaPending v-else-if="item.status === 'pending'" :item="item" :specs="specs" :created-at="message.created_at" />

    <MediaFailed
      v-else
      :item="item"
      :can-switch="canSwitch"
      :streaming="message.status === 'streaming'"
      @version="index => emit('media-version', { mediaId: item.id, index })"
      @hide="pick => emit('media-hide', { mediaId: item.id, ...pick, then: null })"
      @retry="model => emit('regenerate', { mediaId: item.id, model })"
      @reword="openPrompt(item)"
      @request="requestItem = item"
      @dismiss="dismiss(item)"
    />

    <PromptBox
      v-if="promptBox?.mediaId === item.id"
      :key="promptBox.edit ? 'change' : 'new'"
      v-model="promptBox.text"
      v-model:refs="promptBox.refs"
      :conv-id="convId"
      :start-refs="promptBox.start"
      :ref-limit="refLimit(item)"
      :placeholder="promptBox.edit ? 'Describe the change…' : 'Prompt for the new version…'"
      :hint="promptBox.edit ? 'Starts from this picture' : 'Makes a new one from the prompt'"
      :submit-label="promptBox.edit ? 'Edit' : 'Redo'"
      @submit="submitPrompt(item)"
      @cancel="promptBox = null"
    >
      <template v-if="canChange(item)" #top>
        <div class="seg redo-mode" role="group" aria-label="New version or change this one">
          <button :class="{ on: !promptBox.edit }" :aria-pressed="!promptBox.edit" @click="switchSide(item, false)">
            <svg class="ic sm"><use href="#s-refresh" /></svg>New version
          </button>
          <button :class="{ on: promptBox.edit }" :aria-pressed="promptBox.edit" @click="switchSide(item, true)">
            <svg class="ic sm"><use href="#s-pencil" /></svg>Change this one
          </button>
        </div>
      </template>
      <RedoOptions v-if="!promptBox.edit" v-model="promptBox.opts" v-bind="choicesFor(item)" />
    </PromptBox>
  </div>
  <RequestDialog
    v-if="requestItem"
    :request="requestItem.request"
    :response="requestItem.response"
    :error="requestItem.status === 'error' ? (requestItem.error ?? '') : ''"
    @close="requestItem = null"
  />
</template>

<style scoped>
/* A picture or video sits on the page as itself (no box): its controls float over it on hover */
.media-item {
  position: relative;
  width: fit-content;
  max-width: 100%;
}
/* Two tries side by side need the row, not one picture's width */
.media-item.wide {
  width: 100%;
}
.frame {
  --player-max-h: var(--media-max-h, 30.6667rem);
  --player-radius: var(--r-lg);
  position: relative;
  border-radius: var(--r-lg);
  background: #000;
}
.frame img {
  display: block;
  max-width: 100%;
  max-height: var(--media-max-h, 30.6667rem);
  width: auto;
  height: auto;
  border-radius: var(--r-lg);
}
.frame img {
  cursor: zoom-in;
}
/* Clear of the player's controls */
.media-item.video .frame::after {
  bottom: 2.6667rem;
}
/* Audio has no picture to float over: a dark strip holds the controls above the player */
.media-item.audio .frame,
.media-item.transcript .frame {
  min-width: 22rem;
  padding: 2.9333rem 0.5333rem 0.5333rem;
  background: var(--spanel2);
  border: 1px solid var(--sborder);
}
.top-left {
  position: absolute;
  top: 0.5333rem;
  left: 0.5333rem;
  z-index: 1;
  display: flex;
  gap: 0.4rem;
}
.earlier-badge {
  display: grid;
  place-items: center;
  height: 1.8667rem;
  padding: 0 0.5333rem;
  border-radius: 66.6rem;
  background: rgb(0 0 0 / 60%);
  color: #fff;
  cursor: help;
}
.media-tools {
  position: absolute;
  top: 0.5333rem;
  right: 0.5333rem;
  z-index: 1;
  display: flex;
  gap: 0.4rem;
  opacity: 0;
  transition: opacity 0.15s;
}
.frame:hover .media-tools,
.media-tools:focus-within,
.media-tools:has([aria-expanded='true']) {
  opacity: 1;
}
@media (hover: none) {
  .media-tools {
    opacity: 1;
  }
}
.redo-mode {
  align-self: flex-start;
}
.media-item .media-audio {
  display: block;
  width: 100%;
  min-width: 17.3333rem;
}
</style>
