<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { ref, computed, inject, onMounted, onBeforeUnmount } from 'vue'
import { chatModelsKey } from '../../injection'
import type { MediaCard } from '../../composables/chatConversationsApi'
import type { ImageModel, VideoModel } from '../../composables/chatModelsApi'
import { chatMediaPreviewUrl, chatMediaUrl } from '../../composables/useChat'
import type {
  GenerationItem,
  ImagePick,
  RedoChoice,
  RedoChoices,
  RegenerateRequest,
  UiMessage,
} from '../../composables/studioTypes'
import { videoImageLimit } from '../../composables/useStudioAttachments'
import { bigView } from '../../utils/chatMedia'
import { afterHiding, earlierWording, shownIndex, stepFrom } from '../../utils/mediaVersions'
import { cardParams, cardRefFiles, cardSpecs } from '../../utils/cardSpecs'
import MediaInfo from './MediaInfo.vue'
import ModelPicker from './ModelPicker.vue'
import MediaVersionNav from './MediaVersionNav.vue'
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

// Model catalogues, provided by ChatView, for "Try another model"
const KIND_LABEL: Readonly<Record<string, string>> = { image: 'Image', video: 'Video', audio: 'Audio' }
const chatModels = inject(chatModelsKey, { text: [], image: [], video: [], audio: [] })

// Ticking clock for "rendering 1:23" on pending videos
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
  const created = Date.parse(props.message.created_at ?? '')
  const start = Number.isNaN(created) ? now.value : created
  const seconds = Math.max(0, Math.floor((now.value - start) / TICK_MS))
  return `${String(Math.floor(seconds / SECONDS_PER_MINUTE))}:${String(seconds % SECONDS_PER_MINUTE).padStart(2, '0')}`
}

// The settings this item was made with (see utils/cardSpecs)
const params = computed(() => cardParams(props.item.params))
const specs = computed(() => cardSpecs(props.item.kind, params.value))

const mediaUrl = (item: MediaCard): string => chatMediaUrl(props.convId, item.file ?? '')
// What's shown in the chat: a scaled-down copy (a big chat's full images add up)
const mediaPreview = (item: MediaCard): string => chatMediaPreviewUrl(props.convId, item.file ?? '')

const big = (item: MediaCard): GenerationItem => bigView(item, props.message, props.convId)

const canRemake = (item: MediaCard): boolean =>
  item.status === 'done' && item.source === 'generated' && !!item.prompt && props.message.status !== 'streaming'

// A card's versions (failed attempts too): the bar on the picture steps through them; the one showing is the real
// one, what the chat sends as context and references from then on
const NOUN: Record<MediaCard['kind'], string> = { image: 'picture', video: 'video', audio: 'audio' }
const back = (item: MediaCard): number | null => stepFrom(item, -1, false)
function dismiss(item: MediaCard): void {
  emit('media-hide', { mediaId: item.id, index: shownIndex(item), hidden: true, then: afterHiding(item) })
}
// Made from an earlier wording of the prompt than the one it has now
const fromEarlier = (item: MediaCard): string | null =>
  earlierWording(item.prompt_version, props.promptVersion, props.promptHistory)

// The box ↻ opens: one prompt, applied to this picture alone, two ways (a switch at its top, pictures only).
// New version re-runs the words (pre-filled) with the pictures the card was made from (take any away or add
// more) at a shape, size and length you can change. Change this one sends the picture itself back as the
// reference with a description of the change, so it starts with no other pictures and keeps its shape.
interface PromptSide {
  text: string
  /** Pictures it began with, to tell whether they were changed. */
  start: string[]
  refs: string[]
}
interface PromptState extends PromptSide {
  mediaId: string
  edit: boolean
  /** The shape, size and length to remake it at, and what the card was made with. */
  opts: RedoChoice
  startOpts: RedoChoice
  /** What the other side of the switch held, so flipping back loses nothing. */
  stash: PromptSide | null
}
const promptBox = ref<PromptState | null>(null)
function sideFor(item: MediaCard, edit: boolean): PromptSide {
  const start = edit ? [] : cardRefFiles(item.params)
  return { text: edit ? '' : (item.prompt ?? ''), start, refs: [...start] }
}
function openPrompt(item: MediaCard): void {
  const opts = madeWith(item)
  promptBox.value = {
    mediaId: item.id,
    edit: false,
    ...sideFor(item, false),
    opts: { ...opts },
    startOpts: opts,
    stash: null,
  }
}
function switchSide(item: MediaCard, edit: boolean): void {
  const box = promptBox.value
  if (!box || box.edit === edit) return
  const here: PromptSide = { text: box.text, start: box.start, refs: box.refs }
  Object.assign(box, { edit, ...(box.stash ?? sideFor(item, edit)), stash: here })
}
// Only a finished picture can be changed (a video or audio is only made again)
const canChange = (item: MediaCard): boolean => item.kind === 'image' && !!item.file
// What the card was made with ('' where the model's default was used)
function madeWith(item: MediaCard): RedoChoice {
  const p = item.params ?? {}
  const text = (v: unknown): string => (typeof v === 'string' ? v : '')
  return {
    aspect_ratio: text(p['aspect_ratio']),
    resolution: text(p['resolution']),
    duration: typeof p['duration'] === 'number' ? p['duration'] : '',
  }
}
// The card's model, from the catalogue
function cardModel(item: MediaCard): ImageModel | VideoModel | undefined {
  return item.kind === 'video'
    ? chatModels.video.find(m => m.id === item.model)
    : chatModels.image.find(m => m.id === item.model)
}
// What the card's model offers to remake it at
function choicesFor(item: MediaCard): RedoChoices {
  const info = cardModel(item)
  if (!info) return { ratios: [], resolutions: [], durations: [] }
  return {
    ratios: (info.aspect_ratios ?? []).filter(r => r !== 'auto'),
    resolutions: info.resolutions ?? [],
    durations: 'durations' in info ? (info.durations ?? []) : [],
  }
}
// Only what was changed is sent: the rest stays as the card had it
function changedOpts(box: PromptState): Partial<RegenerateRequest> {
  const out: Partial<RegenerateRequest> = {}
  if (box.opts.aspect_ratio && box.opts.aspect_ratio !== box.startOpts.aspect_ratio)
    out.aspect_ratio = box.opts.aspect_ratio
  if (box.opts.resolution && box.opts.resolution !== box.startOpts.resolution) out.resolution = box.opts.resolution
  if (box.opts.duration !== '' && box.opts.duration !== box.startOpts.duration) out.duration = box.opts.duration
  return out
}
// How many pictures the card's model takes (a video model's own limits; images take the usual most)
function refLimit(item: MediaCard): number | undefined {
  if (item.kind !== 'video') return undefined
  return videoImageLimit(chatModels.video.find(m => m.id === item.model))
}
const sameFiles = (a: readonly string[], b: readonly string[]): boolean =>
  a.length === b.length && a.every((file, i) => file === b[i])
function submitPrompt(item: MediaCard): void {
  const box = promptBox.value
  if (!box?.text.trim()) return
  promptBox.value = null
  // Pictures are sent only when they differ from what the card already had
  const changed = box.edit ? box.refs.length > 0 : !sameFiles(box.refs, box.start)
  emit('regenerate', {
    mediaId: item.id,
    model: item.model ?? null,
    prompt: box.text.trim(),
    edit: box.edit,
    ...(changed ? { refs: box.refs } : {}),
    ...changedOpts(box),
  })
}

// The media item whose provider request and response are open (RequestDialog)
const requestItem = ref<MediaCard | null>(null)
</script>

<template>
  <div class="media-item" :class="[item.kind, { failed: item.status === 'error' }]">
    <div v-if="item.status === 'done' && item.file" class="frame">
      <img
        v-if="item.kind === 'image'"
        :src="mediaPreview(item)"
        :alt="item.prompt || 'generated image'"
        loading="lazy"
        decoding="async"
        @click="emit('open-media', big(item))"
      />
      <audio v-else-if="item.kind === 'audio'" :src="mediaUrl(item)" class="media-audio" controls></audio>
      <video v-else :src="mediaUrl(item)" controls loop playsinline preload="metadata"></video>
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
          class="media-btn"
          :aria-label="`Redo ${NOUN[item.kind]}`"
          @click.stop="openPrompt(item)"
        >
          <svg class="ic"><use href="#s-refresh" /></svg>
        </button>
        <template v-if="item.kind === 'image'">
          <button
            v-tip="'Use in Image mode'"
            class="media-btn"
            aria-label="Use in Image mode"
            @click.stop="emit('use-image', { file: item.file, mode: 'image' })"
          >
            <svg class="ic"><use href="#s-image" /></svg>
          </button>
          <button
            v-tip="'Use in Video mode'"
            class="media-btn"
            aria-label="Use in Video mode"
            @click.stop="emit('use-image', { file: item.file, mode: 'video' })"
          >
            <svg class="ic"><use href="#s-film" /></svg>
          </button>
        </template>
        <a
          v-tip="'Download'"
          :href="mediaUrl(item)"
          :download="item.file"
          class="media-btn"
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

    <div v-else-if="item.status === 'pending'" class="media-pending">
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

    <div v-else class="media-error">
      <strong>
        {{ KIND_LABEL[item.kind] || 'Video' }}
        {{ item.moderated ? 'blocked by moderation' : 'failed' }}
      </strong>
      <span>{{ item.error || 'Unknown error' }}</span>
      <!-- Nothing retries automatically — the user picks -->
      <div v-if="item.source === 'generated' && item.prompt && message.status !== 'streaming'" class="error-actions">
        <button
          v-if="back(item) !== null && canSwitch"
          v-tip="'Back to the previous version'"
          class="iconbtn"
          aria-label="Back to the previous version"
          @click="emit('media-version', { mediaId: item.id, index: back(item) ?? 0 })"
        >
          <svg class="ic"><use href="#s-chevL" /></svg>
        </button>
        <button
          v-tip="'Try again'"
          class="iconbtn"
          aria-label="Try again"
          @click="emit('regenerate', { mediaId: item.id, model: null })"
        >
          <svg class="ic"><use href="#s-refresh" /></svg>
        </button>
        <button
          v-tip="'Try again with a new prompt'"
          class="iconbtn"
          aria-label="Try again with a new prompt"
          @click="openPrompt(item)"
        >
          <svg class="ic"><use href="#s-pencil" /></svg>
        </button>
        <ModelPicker
          :model-value="''"
          :models="chatModels[item.kind] || []"
          :kind="item.kind"
          :label="KIND_LABEL[item.kind] || 'Video'"
          :allow-none="false"
          trigger-text="Try another model"
          trigger-icon="#s-spark"
          @update:model-value="model => model && emit('regenerate', { mediaId: item.id, model })"
        />
        <button
          v-if="item.request"
          v-tip="'View request'"
          class="iconbtn"
          aria-label="View request"
          @click="requestItem = item"
        >
          <svg class="ic"><use href="#s-code" /></svg>
        </button>
        <button
          v-if="canSwitch"
          v-tip="'Hide this failed attempt (kept: the arrows can show it again)'"
          class="iconbtn"
          aria-label="Dismiss"
          @click="dismiss(item)"
        >
          <svg class="ic"><use href="#s-close" /></svg>
        </button>
      </div>
      <div class="error-nav">
        <MediaVersionNav
          :item="item"
          :can-switch="canSwitch"
          @step="index => emit('media-version', { mediaId: item.id, index })"
          @hide="pick => emit('media-hide', { mediaId: item.id, ...pick, then: null })"
        />
      </div>
    </div>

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
.frame {
  position: relative;
  border-radius: var(--r-lg);
  background: #000;
}
.frame img,
.frame video {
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
/* Audio has no picture to float over: a dark strip holds the controls above the player */
.media-item.audio .frame {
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
.media-item :deep(.media-btn) {
  border: none;
  cursor: pointer;
  display: grid;
  place-items: center;
  width: 2.1333rem;
  height: 2.1333rem;
  border-radius: 0.5333rem;
  background: rgb(0 0 0 / 55%);
  color: white;
  text-decoration: none;
}
.media-item :deep(.media-btn:hover),
.media-item :deep(.media-btn.on) {
  background: rgb(0 0 0 / 80%);
}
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
.media-item.image .media-pending {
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
  color: var(--accent2);
}
.pending-prompt {
  position: relative;
  font-size: 0.8rem;
  color: var(--text2);
  text-align: center;
  max-width: 90%;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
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
  color: var(--text2);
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
.redo-mode {
  align-self: flex-start;
}
.media-item .media-audio {
  display: block;
  width: 100%;
  min-width: 17.3333rem;
}
</style>
