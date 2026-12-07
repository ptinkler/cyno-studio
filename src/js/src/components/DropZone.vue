<script setup lang="ts">
import { computed, ref } from 'vue'
import { usePasteFiles } from '../composables/usePasteFiles'
import { accepts } from '../utils/files'

// Where files come in, as on most upload pages: one wide box to drop them on, click (or Enter) to choose them,
// or paste them anywhere while it's on screen. Only files `accept` allows are passed on ('files'). The heading is
// the slot; `hint` is a quiet line under it (what's allowed). Other ways in (the library) go beside it, not in it.
const props = withDefaults(
  defineProps<{
    /** As a file input's accept: "image/png,image/jpeg", "image/*", ".zip". */
    accept: string
    multiple?: boolean | undefined
    disabled?: boolean | undefined
    /** Lit as if files were over it (files dragged over the dialog it's in). */
    highlight?: boolean | undefined
    /** The icon (a sprite id). */
    icon?: string | undefined
    /** A lower box, where it sits over a grid it shouldn't push far down. */
    compact?: boolean | undefined
    /** A click opens the media library ('library'), which has its own uploads, instead of the file chooser. */
    library?: boolean | undefined
  }>(),
  { multiple: true, disabled: false, highlight: false, icon: '#s-image', compact: false, library: false },
)
const emit = defineEmits<{ files: [files: File[]]; library: [] }>()
const dragging = ref(false)
const input = ref<HTMLInputElement | null>(null)
const lit = computed(() => dragging.value || props.highlight)
const pasteKey = /Mac|iPhone|iPad/.test(navigator.userAgent) ? '⌘V' : 'Ctrl+V'

function take(files: Iterable<File>): void {
  dragging.value = false
  if (props.disabled) return
  const wanted = [...files].filter(f => accepts(props.accept, f))
  if (wanted.length) emit('files', props.multiple ? wanted : wanted.slice(0, 1))
}
function choose(): void {
  if (props.disabled) return
  if (props.library) emit('library')
  else input.value?.click()
}
function onPick(): void {
  const el = input.value
  if (!el) return
  const files = [...(el.files ?? [])]
  el.value = ''
  take(files)
}
function onLeave(event: DragEvent): void {
  if (!(event.currentTarget as Node).contains(event.relatedTarget as Node | null)) dragging.value = false
}
usePasteFiles(take)
</script>

<template>
  <div
    class="dropzone"
    :class="{ lit, busy: disabled, compact }"
    role="button"
    tabindex="0"
    :aria-disabled="disabled"
    @click="choose"
    @keydown.enter.prevent="choose"
    @keydown.space.prevent="choose"
    @dragover.prevent="dragging = true"
    @dragleave="onLeave"
    @drop.prevent.stop="take($event.dataTransfer?.files ?? [])"
  >
    <input ref="input" type="file" :accept="accept" :multiple="multiple" hidden @change="onPick" @click.stop />
    <span class="halo"
      ><svg class="ic"><use :href="lit ? '#s-upload' : icon" /></svg
    ></span>
    <p class="title">
      <template v-if="lit">Drop to upload</template>
      <slot v-else></slot>
    </p>
    <p class="how">
      or <u>{{ library ? 'choose from your media' : 'browse' }}</u> · paste with {{ pasteKey }}
    </p>
    <p v-if="$slots['hint']" class="hint"><slot name="hint"></slot></p>
  </div>
</template>

<style scoped>
.dropzone {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.2667rem;
  min-height: 11rem;
  padding: 1.6rem 1.2rem;
  border: 2px dashed var(--sborder);
  border-radius: var(--r-lg);
  background: var(--sbg2);
  color: var(--smuted);
  text-align: center;
  cursor: pointer;
  transition:
    border-color 0.12s,
    background 0.12s;
}
.dropzone.compact {
  min-height: 7.3333rem;
  padding: 1rem 1.2rem;
}
.dropzone:hover,
.dropzone:focus-visible,
.dropzone.lit {
  border-color: var(--saccent);
  background: var(--saccent-soft);
}
.dropzone:focus-visible {
  outline: none;
}
.dropzone.busy {
  opacity: 0.5;
  pointer-events: none;
}
.halo {
  display: grid;
  place-items: center;
  width: 3.2rem;
  height: 3.2rem;
  margin-bottom: 0.4rem;
  border-radius: 50%;
  background: var(--saccent-soft);
  color: var(--saccent);
}
.halo .ic {
  width: 1.6rem;
  height: 1.6rem;
}
.compact .halo {
  width: 2.4rem;
  height: 2.4rem;
  margin-bottom: 0.2rem;
}
.compact .halo .ic {
  width: 1.2rem;
  height: 1.2rem;
}
.title {
  color: var(--sfg);
  font-size: 0.9333rem;
  font-weight: 600;
}
.how {
  font-size: 0.8333rem;
}
.how u {
  color: var(--saccent);
  text-underline-offset: 2px;
}
.hint {
  color: var(--sfaint);
  font-size: 0.7333rem;
}
</style>
