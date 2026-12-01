<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { ref } from 'vue'
import type { Directive } from 'vue'
import { imagesIn } from '../../utils/files'
import RefStrip from './RefStrip.vue'

// A box for one prompt. Given a chat (`convId`) it also takes reference
// pictures — pasted, dropped, uploaded or from the library — the way the main
// prompt does; `refs` is the set to send.
const props = withDefaults(
  defineProps<{
    placeholder?: string
    hint?: string
    submitLabel?: string
    convId?: string | undefined
    /** Pictures it begins with. */
    startRefs?: readonly string[] | undefined
    /** How many pictures the model takes. */
    refLimit?: number | undefined
    /** It can be sent empty: what an empty send does, which the button then says (↻ and this) instead of ↑. */
    emptyLabel?: string | undefined
  }>(),
  {
    placeholder: '',
    hint: '',
    submitLabel: 'Redo',
    convId: undefined,
    startRefs: () => [],
    refLimit: undefined,
    emptyLabel: '',
  },
)
const emit = defineEmits<{ submit: []; cancel: [] }>()
const text = defineModel<string>({ default: '' })
const refs = defineModel<string[]>('refs', { default: () => [] })

// A switch above the words (pictures) puts ✕ beside it; without one ✕ sits by the send button
const slots = defineSlots<{ top?: () => unknown; default?: () => unknown }>()
const uploading = ref(false)
// RefStrip's exposed methods
const strip = ref<{ addFiles: (list: Iterable<File>) => void; discard: () => void } | null>(null)
const dragging = ref(false)

// Opens ready to type at the end of what's there, sized to it; grows as it's typed into, up to a point
const MAX_PX = 240
function fit(el: HTMLTextAreaElement): void {
  el.style.height = 'auto'
  el.style.height = `${String(Math.min(el.scrollHeight, MAX_PX))}px`
}
const vFocusEnd: Directive<HTMLTextAreaElement> = {
  mounted: el => {
    fit(el)
    el.focus({ preventScroll: true })
    el.setSelectionRange(el.value.length, el.value.length)
  },
}
function onInput(event: Event): void {
  if (event.target instanceof HTMLTextAreaElement) fit(event.target)
}
const empty = (): boolean => !text.value.trim()
const canSubmit = (): boolean => (!!props.emptyLabel || !empty()) && !uploading.value
// Sent empty, it does it again: the button shows ↻ until something is typed, then ↑
const again = (): boolean => !!props.emptyLabel && empty()

function submit(): void {
  if (!uploading.value) emit('submit')
}
function cancel(): void {
  strip.value?.discard()
  emit('cancel')
}
function onPaste(event: ClipboardEvent): void {
  const pictures = imagesIn(event.clipboardData?.files)
  if (!strip.value || !pictures.length) return
  event.preventDefault()
  strip.value.addFiles(pictures)
}
function onDrop(event: DragEvent): void {
  dragging.value = false
  strip.value?.addFiles(event.dataTransfer?.files ?? [])
}
</script>

<template>
  <div
    class="prompt-box"
    :class="{ drag: dragging }"
    @dragover.prevent="dragging = !!props.convId"
    @dragleave.prevent="dragging = false"
    @drop.prevent="onDrop"
  >
    <div v-if="slots.top" class="pb-head">
      <slot name="top" />
      <button v-tip="'Cancel'" class="iconbtn pb-close" aria-label="Cancel" @click="cancel">
        <svg class="ic"><use href="#s-close" /></svg>
      </button>
    </div>
    <textarea
      v-model="text"
      v-focus-end
      class="pb-text"
      rows="1"
      :placeholder="placeholder"
      @input="onInput"
      @keydown.enter.exact.prevent="canSubmit() && submit()"
      @keydown.esc="cancel"
      @paste="onPaste"
    ></textarea>
    <div class="pb-foot">
      <RefStrip
        v-if="props.convId"
        ref="strip"
        v-model="refs"
        v-model:busy="uploading"
        :conv-id="props.convId"
        :start="props.startRefs"
        :limit="props.refLimit"
      />
      <slot />
      <span class="pb-spacer"></span>
      <span v-if="uploading" class="pb-note">Uploading…</span>
      <button v-if="!slots.top" v-tip="'Cancel'" class="iconbtn pb-close" aria-label="Cancel" @click="cancel">
        <svg class="ic"><use href="#s-close" /></svg>
      </button>
      <button
        v-tip="again() ? emptyLabel : hint || submitLabel"
        class="pb-send"
        :aria-label="again() ? emptyLabel : submitLabel"
        :disabled="!canSubmit()"
        @click="submit"
      >
        <svg class="ic"><use :href="again() ? '#s-refresh' : '#s-send'" /></svg>
      </button>
    </div>
  </div>
</template>

<style scoped>
/* The box ↻ opens under a picture, video or the words: built like the composer */
.prompt-box {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  margin-top: 0.5333rem;
  padding: 0.5333rem 0.6667rem 0.6667rem;
  border: 1px solid var(--sborder);
  border-radius: 0.9333rem;
  background: var(--spanel2);
  transition: border-color 0.15s;
}
.prompt-box:focus-within {
  border-color: color-mix(in srgb, var(--saccent) 55%, var(--sborder));
}
.prompt-box.drag {
  border-color: var(--saccent);
}
.pb-head {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 2rem;
}
.pb-head .pb-close {
  margin-left: auto;
}
/* No field of its own inside the box (the app's field border and focus ring are overridden): the box is the field */
.prompt-box textarea.pb-text,
.prompt-box textarea.pb-text:is(:hover, :focus, :focus-visible) {
  width: 100%;
  min-height: 1.6rem;
  padding: 0.2667rem;
  border-color: transparent;
  background: transparent;
  color: var(--sfg);
  font: inherit;
  font-size: 0.9333rem;
  line-height: 1.5;
  resize: none;
  outline: none;
  box-shadow: none;
}
.pb-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
}
/* Each picture has its own ×; the composer's "clear all" would float over the box's corner */
.prompt-box :deep(.clearrow) {
  display: none;
}
.pb-spacer {
  flex: 1;
}
.pb-note {
  color: var(--sfaint);
  font-size: 0.8rem;
}
.pb-send {
  display: grid;
  place-items: center;
  width: 2.1333rem;
  height: 2.1333rem;
  padding: 0;
  border: none;
  border-radius: 66.6rem;
  background: var(--sfg);
  color: var(--sbg);
  cursor: pointer;
}
.pb-send:hover:not(:disabled) {
  filter: brightness(0.88);
}
.pb-send:disabled {
  opacity: 0.3;
  cursor: default;
}
</style>
