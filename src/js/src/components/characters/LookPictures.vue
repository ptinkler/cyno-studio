<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import { vTip } from '../../directives/tip'
import { noToast, showToastKey } from '../../injection'
import { MAX_IMAGES, newKey } from '../../composables/characterEditor'
import type { EditorImage } from '../../composables/characterEditor'
import type { LibraryEntry } from '../../composables/mediaApi'
import DropZone from '../DropZone.vue'
import MediaPicker from '../media/MediaPicker.vue'

// The pictures of one look: added from the library or the device, dragged into order, removed.
defineProps<{
  /** Another dialog is on top: pasted pictures are for that one. */
  covered?: boolean | undefined
}>()
const images = defineModel<EditorImage[]>({ required: true })

const showToast = inject(showToastKey, noToast)
const dragFrom = ref<number | null>(null) // index of the image being dragged
const pickerOpen = ref(false)
const total = computed(() => images.value.length)

function addFiles(files: Iterable<File>): void {
  const pictures = [...files].filter(f => f.type.startsWith('image/'))
  const room = MAX_IMAGES - total.value
  if (pictures.length > room) showToast(`Up to ${String(MAX_IMAGES)} images per look`, 'error')
  images.value = [
    ...images.value,
    ...pictures
      .slice(0, room)
      .map((file): EditorImage => ({ kind: 'file', file, preview: URL.createObjectURL(file), key: newKey() })),
  ]
}

function addFromLibrary(items: readonly LibraryEntry[]): void {
  images.value = [
    ...images.value,
    ...items.slice(0, MAX_IMAGES - total.value).map((item): EditorImage => ({
      kind: 'media',
      mediaId: item.id,
      preview: item.thumb_url || item.url,
      key: newKey(),
    })),
  ]
}

function removeImage(img: EditorImage): void {
  if (img.kind === 'file') URL.revokeObjectURL(img.preview)
  images.value = images.value.filter(x => x !== img)
}

function moveImage(from: number | null, to: number): void {
  if (from === null || from === to) return
  const list = [...images.value]
  list.splice(to, 0, ...list.splice(from, 1))
  images.value = list
}

// Drag a thumbnail onto another to put it there (images dropped from outside are added)
function onDragStart(event: DragEvent, i: number): void {
  dragFrom.value = i
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
}

function onDropOn(event: DragEvent, i: number): void {
  if (dragFrom.value === null) {
    addFiles(event.dataTransfer?.files ?? [])
    return
  }
  moveImage(dragFrom.value, i)
  dragFrom.value = null
}
</script>

<template>
  <div class="pictures">
    <label
      >Images <span class="count">{{ total }}/{{ MAX_IMAGES }}</span></label
    >
    <div
      v-if="images.length"
      class="images"
      :style="{ '--max-images': MAX_IMAGES }"
      @dragover.prevent
      @drop.prevent="addFiles($event.dataTransfer?.files ?? [])"
    >
      <div
        v-for="(img, i) in images"
        :key="img.key"
        v-tip="'Drag to reorder'"
        class="img"
        :class="{ main: i === 0, pending: img.kind !== 'saved', dragging: dragFrom === i }"
        draggable="true"
        @dragstart="onDragStart($event, i)"
        @dragend="dragFrom = null"
        @dragover.prevent
        @drop.prevent.stop="onDropOn($event, i)"
      >
        <img :src="img.preview" alt="" draggable="false" />
        <span v-if="i === 0" class="main-tag">main</span>
        <span v-else class="pos-tag">{{ i + 1 }}</span>
        <button
          v-if="i > 0"
          v-tip="'Make this the main image'"
          class="img-btn star"
          aria-label="Make this the main image"
          @click="moveImage(i, 0)"
        >
          <svg class="ic sm"><use href="#s-star" /></svg>
        </button>
        <button v-tip="'Remove'" class="xbtn onpic img-btn x-btn" aria-label="Remove" @click="removeImage(img)">
          <svg class="ic"><use href="#s-close" /></svg>
        </button>
      </div>
    </div>
    <template v-if="total < MAX_IMAGES">
      <button type="button" class="btn frommedia" @click="pickerOpen = true">
        <svg class="ic"><use href="#s-grid" /></svg> Choose from your media
      </button>
      <p class="or" aria-hidden="true"><span>or</span></p>
      <DropZone
        class="zone"
        :disabled="covered || pickerOpen"
        :compact="total > 0"
        accept="image/png,image/jpeg,image/webp,image/gif"
        @files="addFiles"
      >
        Drag & drop pictures here
        <template #hint>PNG, JPG, WebP or GIF · {{ MAX_IMAGES - total }} more allowed</template>
      </DropZone>
    </template>

    <MediaPicker
      :open="pickerOpen"
      title="Add images to the character"
      :max="MAX_IMAGES - total"
      source="all"
      @pick="addFromLibrary"
      @close="pickerOpen = false"
    />
  </div>
</template>

<style scoped>
.pictures {
  display: flex;
  flex-direction: column;
  gap: 0.6667rem;
}
.count {
  text-transform: none;
  letter-spacing: 0;
}

/* All the images a character can have fit on one line, each as big as that allows */
.images {
  display: grid;
  grid-template-columns: repeat(var(--max-images), minmax(0, 1fr));
  gap: 0.5333rem;
}

.img {
  position: relative;
  aspect-ratio: 1;
  border-radius: 0.6667rem;
  overflow: hidden;
  border: 1px solid var(--sborder);
  background: var(--spanel2);
}

.img.main {
  border-color: var(--saccent);
}

.img[draggable='true'] {
  cursor: grab;
}

.img.dragging {
  opacity: 0.4;
}

.img img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

/* The two ways in, one under the other: the library, or a drop */
.or {
  display: flex;
  align-items: center;
  gap: 0.6667rem;
  margin: 0.5333rem 0;
  color: var(--sfaint);
  font-size: 0.8rem;
}
.or::before,
.or::after {
  content: '';
  flex: 1;
  border-top: 1px solid var(--sborder2);
}
.images + .frommedia {
  margin-top: 0.5333rem;
}
.frommedia {
  width: 100%;
  min-height: 2.6667rem;
  justify-content: center;
}

.main-tag {
  position: absolute;
  left: 0.2667rem;
  bottom: 0.2667rem;
  font-size: 0.7333rem;
  padding: 1px 0.4rem;
  border-radius: 0.4rem;
  background: var(--saccent-fill);
  color: #fff;
}

.pos-tag {
  position: absolute;
  left: 0.2667rem;
  bottom: 0.2667rem;
  font-size: 0.7333rem;
  padding: 1px 0.4rem;
  border-radius: 0.4rem;
  background: rgba(0, 0, 0, 0.65);
  color: #fff;
}

.img-btn {
  position: absolute;
  top: 0.2667rem;
  width: 1.4667rem;
  height: 1.4667rem;
  border-radius: 50%;
  border: none;
  background: rgba(0, 0, 0, 0.65);
  color: #fff;
  font-size: 0.8rem;
  cursor: pointer;
}

.x-btn {
  right: 0.2667rem;
}

.star {
  left: 0.2667rem;
}
</style>
