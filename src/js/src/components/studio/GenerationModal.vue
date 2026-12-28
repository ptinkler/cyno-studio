<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useEscapeStack } from '../../composables/useEscapeStack'
import { useFocusTrap } from '../../composables/useFocusTrap'
import { useItemRequest } from '../../composables/useItemRequest'
import type { GenerationItem, ImagePick } from '../../composables/studioTypes'
import { fmtCost, creditsToUsd } from '../../utils/format'
import GenerationDetails from './GenerationDetails.vue'
import RequestDialog from '../chat/RequestDialog.vue'
import MediaPlayer from '../mediaPlayerLazy'
import FrameActions from './FrameActions.vue'

const props = withDefaults(
  defineProps<{
    item?: GenerationItem | null | undefined
    canManage?: boolean | undefined
    /** Studio theme ('dark' | 'light'), so the body-teleported modal keeps the --s* vars. */
    theme?: string | undefined
    /** Just a look, opened over another dialog (the media picker): drawn above it, with nothing that leaves it. */
    lookOnly?: boolean | undefined
    /** Offer Delete (the Media page; a chat's own gallery offers it through canManage). */
    deletable?: boolean | undefined
    /** Opened from a list: there is an item before / after this one to step to (← →). */
    canPrev?: boolean | undefined
    canNext?: boolean | undefined
  }>(),
  { item: null, canManage: false, theme: '', lookOnly: false, deletable: false, canPrev: false, canNext: false },
)
const emit = defineEmits<{
  close: []
  prev: []
  next: []
  favourite: [item: GenerationItem]
  'use-image': [pick: ImagePick]
  'use-settings': [item: GenerationItem]
  regenerate: [item: GenerationItem]
  delete: [item: GenerationItem]
  'open-thread': [id: string]
  'make-character': [item: GenerationItem]
}>()
const card = ref<HTMLElement | null>(null)
useFocusTrap(
  card,
  computed(() => !!props.item),
)

const isVideo = computed(() => props.item?.kind === 'video')
const isError = computed(() => props.item?.status === 'error')
const { exchange, view: viewRequest, close: closeRequest } = useItemRequest() // the "exactly what was sent" dialog
// Pollo bills in credits, everything else in dollars
const costLabel = computed(() => {
  const { credits, cost } = props.item ?? {}
  if (credits) return `${fmtCost(creditsToUsd(credits))} (${String(credits)} cr)`
  return fmtCost(cost)
})
// Only what fits where it was opened: a picture can start an edit, a video, a chat or a character; its own gallery can
// remake it; a look from the picker leads nowhere
const actions = computed(() => !props.lookOnly && ((!isError.value && props.item?.kind === 'image') || props.canManage))
// The picture's or video's own size, once loaded
const size = ref<{ width: number; height: number } | null>(null)
watch(
  () => props.item?.url,
  () => {
    size.value = null
    closeRequest()
  },
)
function onImageSize(event: Event): void {
  const img = event.target
  if (img instanceof HTMLImageElement) size.value = { width: img.naturalWidth, height: img.naturalHeight }
}
// The card widens to show a video at its own size where the window has room; it's only ever scaled down to fit
const cardStyle = computed(() =>
  isVideo.value && size.value
    ? { '--vw': `${String(size.value.width)}px`, '--vr': size.value.width / size.value.height }
    : {},
)
const loop = ref(false) // videos don't autoplay; the user opts into looping
const player = ref<{ handleKey: (event: KeyboardEvent) => boolean } | null>(null)
const frame = ref<File | null>(null) // a frame saved from the video, until it's used or another item shows
watch(
  () => props.item?.url,
  () => {
    frame.value = null
  },
)
function useFrame(pick: ImagePick): void {
  frame.value = null
  emit('use-image', { ...pick, conversation_id: props.item?.conversation_id })
}

// The arrow keys also seek a playing clip and move a text cursor: they step only when nothing like that has focus
const keepsArrows = (el: EventTarget | null): boolean =>
  el instanceof HTMLElement && !!el.closest('media-controller, input, textarea, select, [contenteditable]')
const plain = (e: KeyboardEvent): boolean => !(e.altKey || e.ctrlKey || e.metaKey)
const ARROWS: Readonly<Partial<Record<string, 'prev' | 'next'>>> = { ArrowLeft: 'prev', ArrowRight: 'next' }
function stepOf(event: KeyboardEvent): 'prev' | 'next' | null {
  if (exchange.value || keepsArrows(event.target) || !plain(event)) return null
  const step = ARROWS[event.key]
  return step && { prev: props.canPrev, next: props.canNext }[step] ? step : null
}
function onKey(event: KeyboardEvent): void {
  if (!props.item) return
  if (stepOf(event) === 'prev') emit('prev')
  else if (stepOf(event) === 'next') emit('next')
  else playerKey(event)
}
// The player's own keys (space, , . M L) work anywhere in the viewer that isn't typing or a button
function playerKey(event: KeyboardEvent): void {
  if (exchange.value || keepsArrows(event.target) || event.target instanceof HTMLButtonElement) return
  player.value?.handleKey(event)
}
useEscapeStack(
  computed(() => !!props.item),
  () => {
    emit('close')
  },
)
onMounted(() => {
  window.addEventListener('keydown', onKey)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
})
</script>

<template>
  <!-- Teleport to body (not .studio): .studio is an ancestor of this modal, so it
       isn't in the DOM yet when the Teleport first mounts — resolving .studio then
       fails and the modal never opens. The `studio` class + data-theme re-supply the
       --s* theme vars that would otherwise only cascade from the .studio ancestor. -->
  <Teleport to="body">
    <div
      v-if="item"
      class="gm-back studio"
      :class="{ raised: lookOnly }"
      :data-theme="theme || undefined"
      @click="emit('close')"
    >
      <div
        ref="card"
        class="gm-card"
        :style="cardStyle"
        role="dialog"
        aria-modal="true"
        aria-label="Generation"
        @click.stop
      >
        <button class="overlaybtn gm-x" aria-label="Close" @click="emit('close')">
          <svg class="ic"><use href="#s-close" /></svg>
        </button>

        <div class="gm-layout">
          <div class="gm-media" :class="{ 'is-error': isError }">
            <div v-if="isError" class="gm-err">
              <div class="gm-err-title">{{ item.moderated ? 'Blocked by moderation' : 'Generation failed' }}</div>
              <div class="gm-err-msg">{{ item.error || 'Unknown error' }}</div>
            </div>
            <MediaPlayer
              v-else-if="isVideo"
              ref="player"
              v-model:loop="loop"
              :src="item.url ?? ''"
              :frames="!lookOnly"
              @size="s => (size = s)"
              @frame="f => (frame = f)"
            />
            <div v-else-if="item.kind === 'audio'" class="gm-sound">
              <svg class="ic lg"><use href="#s-audio" /></svg>
              <MediaPlayer ref="player" v-model:loop="loop" :src="item.url ?? ''" kind="audio" />
            </div>
            <img v-else :src="item.url" alt="" @load="onImageSize" />
            <button v-if="canPrev" class="overlaybtn gm-nav gm-prev" aria-label="Previous" @click="emit('prev')">
              <svg class="ic"><use href="#s-chevL" /></svg>
            </button>
            <button v-if="canNext" class="overlaybtn gm-nav gm-next" aria-label="Next" @click="emit('next')">
              <svg class="ic"><use href="#s-chev" /></svg>
            </button>
          </div>

          <div class="gm-side">
            <div class="gm-top">
              <button
                v-if="!isError"
                v-tip="item.favourite ? 'Unfavourite' : 'Favourite'"
                class="iconbtn boxed"
                :class="{ on: item.favourite }"
                :aria-label="item.favourite ? 'Unfavourite' : 'Favourite'"
                :aria-pressed="!!item.favourite"
                @click="emit('favourite', item)"
              >
                <svg class="ic"><use href="#s-star" /></svg>
              </button>
              <a
                v-if="!isError"
                v-tip="'Download'"
                class="iconbtn boxed"
                :href="item.url"
                :download="item.file"
                aria-label="Download"
              >
                <svg class="ic"><use href="#s-download" /></svg>
              </a>
              <button
                v-if="item.request || item.request_in_message"
                v-tip="'What was sent and what came back'"
                class="iconbtn boxed"
                aria-label="View request"
                @click="viewRequest(item)"
              >
                <svg class="ic"><use href="#s-code" /></svg>
              </button>
              <button
                v-if="(canManage || deletable) && !lookOnly"
                v-tip="'Delete'"
                class="iconbtn boxed danger"
                aria-label="Delete"
                @click="emit('delete', item)"
              >
                <svg class="ic"><use href="#s-trash" /></svg>
              </button>
            </div>
            <div class="gm-scroll">
              <GenerationDetails
                :item="item"
                :cost="costLabel"
                :size="size"
                @open-thread="id => emit('open-thread', id)"
              />
            </div>

            <div v-if="frame && !lookOnly" class="gm-actions">
              <FrameActions :frame="frame" @use="useFrame" @clear="frame = null" />
            </div>
            <div v-if="actions" class="gm-actions">
              <div class="gm-grid">
                <!-- Only a picture can start another picture, a video, a chat or a character -->
                <template v-if="!isError && item.kind === 'image'">
                  <button
                    v-tip="'Use in Image mode'"
                    class="btn gm-btn"
                    @click="
                      emit('use-image', { file: item.file, mode: 'image', conversation_id: item.conversation_id })
                    "
                  >
                    <svg class="ic"><use href="#s-image" /></svg>Edit
                  </button>
                  <button
                    v-tip="'Use in Video mode'"
                    class="btn gm-btn"
                    @click="
                      emit('use-image', { file: item.file, mode: 'video', conversation_id: item.conversation_id })
                    "
                  >
                    <svg class="ic"><use href="#s-film" /></svg>Animate
                  </button>
                  <button
                    class="btn gm-btn"
                    @click="emit('use-image', { file: item.file, mode: 'auto', conversation_id: item.conversation_id })"
                  >
                    <svg class="ic"><use href="#s-chat" /></svg>Chat
                  </button>
                  <button class="btn gm-btn" @click="emit('make-character', item)">
                    <svg class="ic"><use href="#s-user" /></svg>Character
                  </button>
                </template>
                <button v-if="canManage" class="btn gm-btn" @click="emit('use-settings', item)">
                  <svg class="ic"><use href="#s-cog" /></svg>Settings
                </button>
                <button
                  v-if="canManage"
                  class="btn gm-btn"
                  :class="{ 'btn-primary': isError }"
                  @click="emit('regenerate', item)"
                >
                  <svg class="ic"><use href="#s-refresh" /></svg>{{ isError ? 'Retry' : 'Regenerate' }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
  <!-- Its own Teleport, so it must NOT be nested inside the modal's Teleport
       (nested teleports to <body> crash on teardown — emitsOptions null). -->
  <RequestDialog
    v-if="exchange && item"
    :request="exchange.request"
    :response="exchange.response"
    :error="exchange.error"
    @close="closeRequest"
  />
</template>

<style scoped>
/* Sound has nothing to show: a speaker over its player */
.gm-sound {
  display: grid;
  place-items: center;
  gap: 1.0667rem;
  width: min(28rem, 100%);
  color: var(--smuted);
}
.gm-sound .mplayer {
  width: 100%;
}
.gm-back {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  background: rgba(0, 0, 0, 0.82);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.6rem;
}
.gm-back.raised {
  z-index: var(--z-modal-top);
}
.gm-card {
  position: relative;
  display: flex;
  gap: 0;
  /* The card, not the window, decides when the picture and its details stack (see the @container below) */
  container-type: inline-size;
  /* A video's own width (or what the window's height leaves of it), its padding, the details and the borders */
  --video-w: calc(min(var(--vw, 0px), (90dvh - 1.3333rem) * var(--vr, 1)) + 21.3333rem + 3px);
  width: min(max(73.3333rem, var(--video-w)), 100% - 1.5rem);
  max-height: 90dvh;
  background: var(--sbg);
  border: 1px solid var(--sborder);
  border-radius: var(--r-xl);
  box-shadow: var(--shadow-modal);
  overflow: hidden;
}
.gm-layout {
  display: flex;
  flex: 1 1 auto;
  min-width: 0;
  min-height: 0;
}
.gm-x {
  position: absolute;
  top: 0.6667rem;
  right: 0.8rem;
  z-index: 2;
}
.gm-nav {
  position: absolute;
  top: 50%;
  translate: 0 -50%;
  z-index: 1;
}
.gm-prev {
  left: 0.6667rem;
}
.gm-next {
  right: 0.6667rem;
}
.gm-media {
  position: relative;
  flex: 1 1 auto;
  min-width: 0;
  display: grid;
  place-items: center;
  background: #000;
  padding: 0.6667rem;
}
.gm-media {
  --player-max-h: calc(90dvh - 1.3333rem);
  --player-radius: 0.5333rem;
}
.gm-media img {
  max-width: 100%;
  max-height: var(--player-max-h);
  object-fit: contain;
  border-radius: var(--player-radius);
}
.gm-media.is-error {
  background: var(--sbg2);
}
.gm-err {
  display: flex;
  flex-direction: column;
  gap: 0.6667rem;
  align-items: center;
  text-align: center;
  padding: 2.1333rem;
  max-width: 29.3333rem;
}
.gm-err-title {
  font-size: 1rem;
  font-weight: 700;
  color: var(--sdanger);
}
.gm-err-msg {
  font-size: 0.8667rem;
  line-height: 1.5;
  color: var(--smuted);
  white-space: pre-wrap;
  word-break: break-word;
}
.gm-side {
  flex: 0 0 20rem;
  display: flex;
  flex-direction: column;
  border-left: 1px solid var(--sborder);
  background: var(--spanel2);
}
.gm-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 0.8rem 1.0667rem;
}
.gm-top {
  display: flex;
  gap: 0.4rem;
  padding: 0.8rem 3.2rem 0 0.8rem; /* clear of the ✕ in the corner */
}
.gm-top .on {
  color: var(--sstar);
}
.gm-top .on .ic {
  fill: currentColor;
}
.gm-actions {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  padding: 0.8rem;
  border-top: 1px solid var(--sborder);
}
/* Every action is a cell with its words, so the column stays even however many show */
.gm-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.4rem;
}
.gm-grid .gm-btn {
  justify-content: center;
}
.gm-grid .gm-btn:last-child:nth-child(odd) {
  grid-column: 1 / -1;
}
/* rem here follows Settings → Text size (in an @media it would not): a larger size stacks sooner */
@container (max-width: 44rem) {
  .gm-layout {
    flex-direction: column;
  }
  .gm-side {
    flex: 1 1 auto;
    border-left: none;
    border-top: 1px solid var(--sborder);
  }
  .gm-scroll {
    padding-top: 0.8rem;
  }
  .gm-media {
    --player-max-h: 50dvh;
  }
}
</style>
