<script setup lang="ts">
import { vRatio } from '../../directives/ratio'
import { vTip } from '../../directives/tip'
import type { Attachment } from '../../composables/useChatAttachments'
import type { RefItem } from '../../utils/refItems'

const props = withDefaults(
  defineProps<{
    attachments?: readonly Attachment[] | undefined
    /** Keys of attachments the selected model can't use. */
    unused?: ReadonlySet<string> | undefined
    /** Attachment key -> the ref it can be mentioned as. */
    insertable?: Readonly<Record<string, RefItem>> | undefined
    /** Image / video mode: references can be added. */
    mediaMode?: boolean | undefined
  }>(),
  {
    attachments: () => [],
    unused: () => new Set<string>(),
    insertable: () => ({}),
    mediaMode: false,
  },
)
defineEmits<{
  library: []
  insert: [attachment: Attachment]
  remove: [attachment: Attachment]
  clear: []
  'remove-unused': []
}>()

const canInsert = (attachment: Attachment, insertable: Readonly<Record<string, RefItem>>): boolean =>
  !attachment.uploading && !!insertable[attachment.key]
</script>

<template>
  <div v-if="props.attachments.length || mediaMode" class="atts">
    <button
      v-if="mediaMode"
      v-tip="'Add references — pick from your media or upload'"
      class="addtile"
      aria-label="Add references — pick from your media or upload"
      @click="$emit('library')"
    >
      <svg class="ic"><use href="#s-plus" /></svg>
    </button>
    <div
      v-for="a in props.attachments"
      :key="a.key"
      v-tip="
        props.unused.has(a.key)
          ? 'This model can\'t use this — it won\'t be sent'
          : canInsert(a, props.insertable)
            ? 'Click to add this reference to the prompt'
            : ''
      "
      class="att"
      :class="{ uploading: a.uploading, ins: canInsert(a, props.insertable), unused: props.unused.has(a.key) }"
      @click="$emit('insert', a)"
    >
      <div v-ratio class="att-media">
        <div v-if="a.audio" v-tip="'Audio reference'" class="att-audio">
          <svg class="ic"><use href="#s-audio" /></svg>
        </div>
        <video
          v-else-if="a.video"
          :src="a.preview ?? undefined"
          muted
          playsinline
          disablepictureinpicture
          preload="metadata"
        ></video>
        <img v-else :src="a.preview ?? undefined" alt="attachment" />
      </div>
      <button v-tip="'Remove'" class="xbtn onpic attx" aria-label="Remove" @click.stop="$emit('remove', a)">
        <svg class="ic"><use href="#s-close" /></svg>
      </button>
      <!-- Hover: a slightly larger still preview (no playback / PiP) -->
      <div class="att-zoom">
        <video
          v-if="a.video"
          :src="a.preview ?? undefined"
          muted
          playsinline
          disablepictureinpicture
          preload="metadata"
        ></video>
        <span v-else-if="a.audio" class="zoom-audio"
          ><svg class="ic lg"><use href="#s-audio" /></svg
        ></span>
        <img v-else :src="a.preview ?? undefined" alt="" />
      </div>
    </div>
  </div>
  <div v-if="props.unused.size" class="unused-note">
    {{ props.unused.size }} attachment{{ props.unused.size === 1 ? '' : 's' }} won't be sent — this model can't use
    {{ props.unused.size === 1 ? 'it' : 'them' }}.
    <button class="linkbtn clearall" @click="$emit('remove-unused')">Remove</button>
  </div>
  <div v-if="props.attachments.length" class="clearrow">
    <button v-tip="'Clear all'" class="iconbtn sm clearicon" aria-label="Clear all" @click="$emit('clear')">
      <svg class="ic sm"><use href="#s-trash" /></svg>
    </button>
  </div>
</template>

<style scoped>
.clearrow {
  position: absolute;
  top: 0.6667rem;
  right: 0.8rem;
  z-index: 2;
}
.atts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
  padding-bottom: 0.4rem;
}
.att {
  position: relative;
  width: 2.6667rem;
  height: 2.6667rem;
}
.att.unused {
  opacity: 0.4;
  filter: grayscale(1);
}
.unused-note {
  padding: 2px 0.8rem 0.4rem;
  font-size: 0.8rem;
  color: var(--swarn);
}
.att.ins {
  cursor: pointer;
}
.att-media {
  position: relative;
  width: 100%;
  height: 100%;
  border-radius: 0.6rem;
  overflow: hidden;
  border: 1px solid var(--sborder);
}
/* A small tile: its ratio runs along the bottom */
.att-media[data-ratio]::after {
  inset: auto 0 0;
  padding: 0;
  border-radius: 0;
  font-size: 0.6667rem;
  text-align: center;
}
.att.ins:hover .att-media {
  border-color: var(--saccent);
}
.att-media video,
.att-media img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.att-audio {
  width: 100%;
  height: 100%;
  display: grid;
  place-items: center;
  font-size: 1.4667rem;
  background: var(--saccent-soft);
}
.att:hover .att-zoom {
  display: block;
}
.att-zoom img,
.att-zoom video {
  display: block;
  max-width: 13.3333rem;
  max-height: 13.3333rem;
  border-radius: 0.3333rem;
}
.zoom-audio {
  display: grid;
  place-items: center;
  width: 8rem;
  height: 4.2667rem;
  font-size: 2rem;
}
/* The +: a small icon button at the start of the row */
.addtile {
  position: relative;
  display: grid;
  place-items: center;
  width: 2.2rem;
  height: 2.2rem;
  padding: 0;
  border-radius: 0.5333rem;
  border: 1px dashed var(--sborder);
  background: none;
  color: var(--smuted);
  cursor: pointer;
}
.addtile:hover {
  border-color: var(--saccent);
  color: var(--sfg);
}
.att.uploading {
  opacity: 0.5;
}
/* Hover: a larger still preview floating above the thumbnail */
.att-zoom {
  position: absolute;
  bottom: calc(100% + 0.4rem);
  left: 50%;
  transform: translateX(-50%);
  display: none;
  z-index: var(--z-popover);
  padding: 0.2rem;
  background: var(--spanel2);
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  box-shadow: var(--shadow-pop);
}
/* The × sits on the thumbnail's corner (its look is the shared .xbtn.onpic) */
.attx {
  position: absolute;
  top: 2px;
  right: 2px;
}
</style>
