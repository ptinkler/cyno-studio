<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import 'media-chrome/dist/media-controller.js'
import 'media-chrome/dist/media-control-bar.js'
import 'media-chrome/dist/media-play-button.js'
import 'media-chrome/dist/media-time-range.js'
import 'media-chrome/dist/media-time-display.js'
import 'media-chrome/dist/media-mute-button.js'
import 'media-chrome/dist/media-volume-range.js'
import 'media-chrome/dist/media-playback-rate-button.js'
import 'media-chrome/dist/media-fullscreen-button.js'
import { rememberVolume } from '../utils/mediaVolume'

// One player for every video and sound in the app: media-chrome's controls around the browser's own element, in
// the app's colours. Its volume is remembered per device; loop, speed and frame stepping are on the bar.
const props = withDefaults(
  defineProps<{
    src: string
    kind?: 'video' | 'audio'
    /** Show the "save this frame" button (videos in the big viewer). */
    frames?: boolean
  }>(),
  { kind: 'video', frames: false },
)
const emit = defineEmits<{
  /** The video's size, once known. */
  size: [{ width: number; height: number }]
  /** The paused frame as a PNG. */
  frame: [File]
}>()
const loop = defineModel<boolean>('loop', { default: false })

const FRAME_S = 1 / 24 // generated clips are 24 fps (Seedance, Kling, Veo, Wan)
const RATES = '0.25 0.5 1 1.5 2'

const media = ref<HTMLVideoElement | HTMLAudioElement | null>(null)
const isVideo = computed(() => props.kind === 'video')
let forget: (() => void) | null = null
// As soon as the element exists, so it never plays a moment at the wrong volume
watch(
  media,
  el => {
    forget?.()
    forget = el ? rememberVolume(el) : null
  },
  { flush: 'sync' },
)
onBeforeUnmount(() => forget?.())

function onMetadata(): void {
  const el = media.value
  if (el instanceof HTMLVideoElement) emit('size', { width: el.videoWidth, height: el.videoHeight })
}

function togglePlay(): void {
  const el = media.value
  if (!el) return
  if (el.paused) void el.play()
  else el.pause()
}

function step(frames: number): void {
  const el = media.value
  if (!el) return
  el.pause()
  el.currentTime = Math.min(Math.max(el.currentTime + frames * FRAME_S, 0), el.duration || 0)
}

function saveFrame(): void {
  const el = media.value
  if (!(el instanceof HTMLVideoElement) || !el.videoWidth) return
  el.pause()
  const canvas = document.createElement('canvas')
  canvas.width = el.videoWidth
  canvas.height = el.videoHeight
  canvas.getContext('2d')?.drawImage(el, 0, 0)
  const at = el.currentTime.toFixed(2).replace('.', '_')
  canvas.toBlob(blob => {
    if (blob) emit('frame', new File([blob], `frame-${at}s.png`, { type: 'image/png' }))
  }, 'image/png')
}

// Space plays, , and . step a frame (videos), M mutes, L loops. The arrows are left alone (the viewer's previous / next).
const KEYS: Readonly<Record<string, () => void>> = {
  ' ': togglePlay,
  m: () => {
    if (media.value) media.value.muted = !media.value.muted
  },
  l: () => {
    loop.value = !loop.value
  },
}
const FRAME_KEYS: Readonly<Record<string, () => void>> = {
  ',': () => {
    step(-1)
  },
  '.': () => {
    step(1)
  },
}

/** Handle a shortcut key; whether it was one. */
function handleKey(event: KeyboardEvent): boolean {
  const keys = isVideo.value ? { ...KEYS, ...FRAME_KEYS } : KEYS
  const run = event.altKey || event.ctrlKey || event.metaKey ? undefined : keys[event.key.toLowerCase()]
  if (!run) return false
  event.preventDefault()
  run()
  return true
}

function onKeydown(event: KeyboardEvent): void {
  if (handleKey(event)) event.stopPropagation()
}

defineExpose({ handleKey })
</script>

<template>
  <media-controller class="mplayer" :class="kind" :audio="isVideo ? undefined : ''" nohotkeys @keydown="onKeydown">
    <video
      v-if="isVideo"
      ref="media"
      slot="media"
      :src="src"
      :loop="loop"
      playsinline
      preload="metadata"
      @loadedmetadata="onMetadata"
    ></video>
    <audio v-else ref="media" slot="media" :src="src" :loop="loop" preload="metadata"></audio>
    <media-control-bar>
      <media-play-button></media-play-button>
      <button
        v-if="isVideo"
        v-tip="'Back one frame (,)'"
        class="mp-btn md"
        aria-label="Back one frame"
        @click="step(-1)"
      >
        <svg class="ic"><use href="#s-chevL" /></svg>
      </button>
      <button
        v-if="isVideo"
        v-tip="'Forward one frame (.)'"
        class="mp-btn md"
        aria-label="Forward one frame"
        @click="step(1)"
      >
        <svg class="ic"><use href="#s-chev" /></svg>
      </button>
      <media-time-range></media-time-range>
      <!-- Sound has no frame or fullscreen buttons, so its time always fits -->
      <media-time-display :class="{ sm: isVideo }" showduration></media-time-display>
      <button
        v-tip="'Loop (L)'"
        class="mp-btn"
        :class="{ on: loop }"
        :aria-pressed="loop"
        aria-label="Loop"
        @click="loop = !loop"
      >
        <svg class="ic"><use href="#s-repeat" /></svg>
      </button>
      <media-playback-rate-button class="md" :rates="RATES"></media-playback-rate-button>
      <media-mute-button></media-mute-button>
      <media-volume-range class="sm"></media-volume-range>
      <button
        v-if="frames && isVideo"
        v-tip="'Save this frame'"
        class="mp-btn"
        aria-label="Save this frame"
        @click="saveFrame"
      >
        <svg class="ic"><use href="#s-image" /></svg>
      </button>
      <media-fullscreen-button v-if="isVideo"></media-fullscreen-button>
    </media-control-bar>
  </media-controller>
</template>

<style scoped>
.mplayer {
  --media-primary-color: var(--sfg);
  --media-secondary-color: transparent;
  --media-control-background: color-mix(in srgb, var(--sbg) 82%, transparent);
  --media-control-hover-background: var(--shover);
  --media-range-bar-color: var(--saccent);
  --media-range-track-background: var(--sborder);
  --media-range-thumb-background: var(--saccent);
  --media-font-family: inherit;
  --media-font-size: 0.8rem;
  --media-button-icon-width: 1.1rem;
  --media-button-icon-height: 1.1rem;
  --media-control-padding: 0.4rem 0.6rem;
  display: inline-block;
  vertical-align: top;
  max-width: 100%;
  border-radius: var(--player-radius, 0);
  overflow: hidden;
}
/* The video keeps its own shape: as wide as fits, no taller than the parent's --player-max-h */
.mplayer video {
  display: block;
  max-width: 100%;
  max-height: var(--player-max-h, none);
  width: auto;
  height: auto;
}
/* Fullscreen: the video fills the screen, centred with its shape kept */
.mplayer:fullscreen {
  border-radius: 0;
}
.mplayer:fullscreen video {
  width: 100%;
  height: 100%;
  max-height: none;
  object-fit: contain;
}
.mplayer.audio {
  display: block;
  width: 100%;
  --media-control-background: var(--srail);
  border: 1px solid var(--sborder);
  border-radius: 0.4rem;
}
/* A small player keeps the main controls: a video's time and the volume slider show from 384px wide, speed and frame steps from 576px */
.mplayer:not([breakpointsm]) .sm,
.mplayer:not([breakpointmd]) .md {
  display: none;
}
.mplayer media-control-bar {
  box-sizing: border-box;
  width: 100%;
}
/* The app's "* { padding: 0 }" reset outranks media-chrome's own :host padding */
.mplayer
  :is(media-play-button, media-mute-button, media-fullscreen-button, media-playback-rate-button, media-time-display) {
  padding: var(--media-control-padding);
}
/* Only the seek bar gives way when space is short: the buttons keep their size and padding */
.mplayer media-control-bar > * {
  flex-shrink: 0;
}
.mplayer media-control-bar > media-time-range {
  flex: 1 1 auto;
  min-width: 3rem;
}
.mp-btn {
  display: inline-grid;
  place-items: center;
  padding: var(--media-control-padding);
  border: 0;
  background: var(--media-control-background);
  color: var(--media-primary-color);
  cursor: pointer;
}
.mp-btn:hover {
  background: var(--media-control-hover-background);
}
.mp-btn.on {
  color: var(--saccent);
}
.mp-btn .ic {
  width: var(--media-button-icon-width);
  height: var(--media-button-icon-height);
}
</style>
