<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { ref, computed } from 'vue'
import { characterImageUrl } from '../../composables/charactersApi'
import type { Character } from '../../composables/charactersApi'
import type { PriceEstimate } from '../../composables/useStudioPrompt'
import type { Attachment } from '../../composables/useChatAttachments'
import type { Mode } from '../../composables/composerPrefs'
import { fmtCost } from '../../utils/format'
import { lookItems } from '../../utils/characterMentions'
import { buildRefItems } from '../../utils/refItems'
import type { RefItem, RefMode } from '../../utils/refItems'
import { useMentionEditor } from '../../composables/useMentionEditor'
import ComposerAttachments from './ComposerAttachments.vue'
import DropZone from '../DropZone.vue'

const props = withDefaults(
  defineProps<{
    modes?: readonly { id: Mode; label: string }[] | undefined
    mode?: Mode | undefined
    draft?: string | undefined
    sending?: boolean | undefined
    canSend?: boolean | undefined
    attachments?: readonly Attachment[] | undefined
    uploading?: boolean | undefined
    enhancing?: boolean | undefined
    /** The provider's price for the current setup (or why there is none), or null. */
    estimate?: PriceEstimate | null | undefined
    /** Keys of attachments the selected model can't use (dimmed, not sent). */
    unused?: ReadonlySet<string> | undefined
    /** The selected video model takes a source video (Recast / motion models). */
    videoInput?: boolean | undefined
    /** The selected model takes an audio clip (lip-sync video models, voice-clone audio models). */
    audioInput?: boolean | undefined
    /** The selected model transcribes a clip (speech to text): audio or video, and no prompt needed. */
    clipInput?: boolean | undefined
    /** The selected video model's reference-to-video config (image/video/audio refs the prompt mentions as [@name]), or null. */
    refMode?: RefMode | null | undefined
    /** Image mode: how many attached pictures the prompt can mention (0: the model takes none). */
    mentionableImages?: number | undefined
    /** Characters whose looks a prompt can mention. */
    characters?: readonly Character[] | undefined
  }>(),
  {
    modes: () => [],
    mode: 'auto',
    draft: '',
    sending: false,
    canSend: false,
    attachments: () => [],
    uploading: false,
    enhancing: false,
    estimate: null,
    unused: () => new Set<string>(),
    videoInput: false,
    audioInput: false,
    clipInput: false,
    refMode: null,
    mentionableImages: 0,
    characters: () => [],
  },
)
const emit = defineEmits<{
  'update:draft': [text: string]
  'update:mode': [mode: Mode]
  send: []
  files: [files: File[]]
  remove: [attachment: Attachment]
  clear: []
  library: []
  enhance: []
  /** A character's look was put in the prompt (by its draft name): its picture should go with it. */
  'mention-look': [name: string]
}>()

const drag = ref(false)
// Audio mode on a voice-clone model (the voice to copy) or speech to text (the clip to transcribe): a drop zone,
// until a clip is attached
const clipZone = computed(
  () =>
    props.mode === 'audio' &&
    (props.audioInput || props.clipInput) &&
    !props.attachments.some(a => a.audio || (props.clipInput && a.video)),
)
const mediaMode = computed(() => props.mode === 'image' || props.mode === 'video')
// Where references can be added with the + tile (Auto can make images too)
const canAdd = computed(() => mediaMode.value || props.mode === 'auto')
// What the prompt can mention: a reference video model's inputs, or the pictures an image model takes
const mentionMode = computed<RefMode | null>(() => {
  if (props.mode === 'video') return props.refMode
  if (props.mode !== 'image' || !props.mentionableImages) return null
  return { types: ['image'], max: props.mentionableImages }
})
const refItems = computed(() => (mentionMode.value ? buildRefItems(props.attachments, mentionMode.value) : []))
const characterItems = computed(() => props.characters.flatMap(c => lookItems(c, characterImageUrl)))
// Offered by @. A character already in the draft stays a pill in every mode (it is sent as their name)
const offered = computed(() =>
  mediaMode.value && props.mentionableImages && mentionMode.value
    ? [...characterItems.value.filter(c => c.preview), ...refItems.value]
    : refItems.value,
)
const mentionable = computed(() => [...refItems.value, ...characterItems.value])
const placeholder = computed(() => {
  if (props.mode === 'audio' && props.clipInput) return 'Nothing to type: send to transcribe the clip'
  if (!offered.value.length) return 'Describe what you want to create…'
  return props.mode === 'video' && !offered.value.some(o => o.type === 'character')
    ? 'Describe what to change… Type @ to add a reference'
    : 'Describe what you want to create… Type @ to add a character or picture'
})
function removeUnused(): void {
  for (const attachment of props.attachments) {
    if (props.unused.has(attachment.key)) emit('remove', attachment)
  }
}

const {
  ed,
  atMenu,
  choices,
  highlighted,
  insertMention,
  toggleMentionMenu,
  onInput,
  onKey,
  onCopy,
  onCut,
  onPaste,
  focusPrompt,
} = useMentionEditor({
  draft: () => props.draft,
  mentionable,
  offered,
  onMention: item => {
    if (item.type === 'character') emit('mention-look', item.name)
  },
  onUpdate: text => {
    emit('update:draft', text)
  },
  onFiles: files => {
    emit('files', files)
  },
  onSend: () => {
    emit('send')
  },
})

// Click-to-insert: map each attachment to its ref so clicking its thumbnail
// drops the [@name] pill into the prompt.
const refByKey = computed<Record<string, RefItem>>(() => Object.fromEntries(refItems.value.map(r => [r.key, r])))
function insertAtt(attachment: Attachment): void {
  const item = refByKey.value[attachment.key]
  if (item) insertMention(item)
}

function onDrop(event: DragEvent): void {
  drag.value = false
  emit('files', [...(event.dataTransfer?.files ?? [])])
}
defineExpose({ focusPrompt })
</script>

<template>
  <div class="compose" @dragover.prevent="drag = true" @dragleave.prevent="drag = false" @drop.prevent="onDrop">
    <div class="cbox" :class="{ drag }" @click.self="ed?.focus()">
      <DropZone
        v-if="clipZone && clipInput"
        class="clipzone"
        accept="audio/*,video/*"
        :multiple="false"
        icon="#s-audio"
        compact
        library
        @files="files => emit('files', files)"
        @library="emit('library')"
      >
        Drag & drop the clip to transcribe here
        <template #hint>Audio or video; without one, the newest clip in this chat is used</template>
      </DropZone>
      <DropZone
        v-else-if="clipZone"
        class="clipzone"
        accept="audio/*"
        :multiple="false"
        icon="#s-audio"
        compact
        library
        @files="files => emit('files', files)"
        @library="emit('library')"
      >
        Drag & drop the voice to copy here
        <template #hint>An audio clip of the voice; without one, the newest audio in this chat is used</template>
      </DropZone>
      <ComposerAttachments
        :attachments="attachments"
        :unused="unused"
        :insertable="refByKey"
        :media-mode="canAdd"
        @library="emit('library')"
        @insert="insertAtt"
        @remove="a => emit('remove', a)"
        @clear="emit('clear')"
        @remove-unused="removeUnused"
      />

      <div
        ref="ed"
        class="ed"
        contenteditable="true"
        role="textbox"
        :data-placeholder="placeholder"
        :data-empty="!draft"
        @input="onInput"
        @keydown="onKey"
        @paste="onPaste"
        @copy="onCopy"
        @cut="onCut"
      ></div>

      <div class="cbar">
        <div class="seg modes" role="group" aria-label="Mode">
          <button
            v-for="md in modes"
            :key="md.id"
            class="mode"
            :class="{ on: mode === md.id }"
            @click="emit('update:mode', md.id)"
          >
            {{ md.label }}
          </button>
        </div>
        <div v-if="offered.length" class="atwrap">
          <button
            v-tip="'Mention a reference'"
            class="clip at"
            aria-label="Mention a reference"
            @mousedown.prevent
            @click="toggleMentionMenu"
          >
            @
          </button>
          <div v-if="atMenu" class="pop atmenu" @mouseleave="atMenu = false">
            <button
              v-for="(r, i) in choices"
              :key="r.key"
              :class="{ on: i === highlighted }"
              @mousedown.prevent
              @click="insertMention(r)"
            >
              <img v-if="r.type === 'image' || r.type === 'character'" :src="r.preview ?? undefined" alt="" />
              <svg v-else class="ic sm pill-ic"><use :href="r.type === 'audio' ? '#s-audio' : '#s-film'" /></svg
              >{{ r.label }}
            </button>
          </div>
        </div>
        <button
          v-if="!canAdd && mode !== 'audio'"
          v-tip="'Add images'"
          class="clip"
          aria-label="Add images"
          @click="emit('library')"
        >
          <svg class="ic"><use href="#s-clip" /></svg>
        </button>
        <button
          v-if="mode === 'image' || mode === 'video'"
          v-tip="'Enhance prompt'"
          class="clip enh"
          :disabled="!props.draft.trim() || enhancing"
          aria-label="Enhance prompt"
          @click="emit('enhance')"
        >
          <svg class="ic"><use :href="enhancing ? '#s-refresh' : '#s-spark'" /></svg>
        </button>
        <span class="note">{{ uploading ? 'Uploading…' : '' }}</span>
        <span v-if="estimate && (mediaMode || mode === 'audio')" v-tip="estimate.tip" class="est">{{
          estimate.usd == null ? 'No quote' : `≈ ${fmtCost(estimate.usd)}`
        }}</span>
        <button
          v-tip="sending ? 'Sending…' : 'Send'"
          class="sendbtn"
          :class="{ busy: sending }"
          :aria-label="sending ? 'Sending' : 'Send'"
          :disabled="!canSend"
          @click="emit('send')"
        >
          <svg class="ic"><use href="#s-send" /></svg>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.est {
  font-size: 0.8333rem;
  color: var(--saccent);
  white-space: nowrap;
}
.compose {
  padding: 0.5333rem 1.4667rem 1.3333rem;
}
.cbox {
  position: relative;
  max-width: var(--measure);
  margin: 0 auto;
  border: 1px solid var(--sborder);
  background: var(--sbg);
  border-radius: var(--r-lg);
  padding: 0.6667rem 0.8rem 0.5333rem;
}
.clipzone {
  margin-bottom: 0.5333rem;
}
.cbox:focus-within {
  border-color: var(--sfaint);
}
.cbox.drag {
  border-color: var(--saccent);
  background: var(--saccent-soft);
}

.modes {
  flex-wrap: wrap;
}
@media (max-width: 900px) {
  .compose {
    padding: 0.5333rem 0.6667rem 0.8rem;
  }
}
.ed {
  width: 100%;
  min-width: 0;
  min-height: 1.4667rem;
  color: var(--sfg);
  max-height: 45dvh;
  overflow-y: auto;
  padding: 0.3333rem 0.4667rem;
  border: 1px solid var(--sborder2);
  border-radius: 0.4rem;
  background: color-mix(in srgb, var(--shover) 28%, var(--sbg));
  font: inherit;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
  cursor: text;
}
.compose .ed:focus-visible {
  outline: none;
  border-color: var(--sfaint);
  box-shadow: none;
}
.ed[data-empty='true']::before {
  content: attr(data-placeholder);
  color: var(--sfaint);
  pointer-events: none;
}
/* Inline reference mention, e.g. [@video1] — styled like the old chip */
.pill {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  vertical-align: middle;
  margin: 0 2px;
  padding: 2px 0.6667rem 2px 0.2rem;
  border: 1px solid var(--sborder);
  border-radius: 0.5333rem;
  background: var(--saccent-soft);
  color: var(--saccent);
  font-size: 0.86em;
  user-select: none;
  white-space: nowrap;
}
.pill img {
  width: 1.3333rem;
  height: 1.3333rem;
  border-radius: 0.3333rem;
  object-fit: cover;
}
.pill-ic {
  font-size: 0.9333rem;
}
.cbar {
  display: flex;
  flex-wrap: wrap; /* on a narrow window the buttons go on to a second line instead of off the edge */
  align-items: center;
  gap: 0.4rem 0.6667rem;
  padding-top: 0.4rem;
}
.atwrap {
  position: relative;
}
.clip.at {
  font-size: 1.2rem;
  font-weight: 700;
}
.atmenu {
  position: absolute;
  bottom: 2.6667rem;
  left: 0;
  z-index: var(--z-menu);
  min-width: 10rem;
  max-height: 16rem;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  padding: 0.2667rem;
}
.atmenu button {
  display: inline-flex;
  align-items: center;
  gap: 0.4667rem;
  text-align: left;
  border: none;
  background: none;
  color: var(--sfg);
  font: inherit;
  font-size: 0.8667rem;
  padding: 0.4rem 0.6rem;
  border-radius: 0.4667rem;
  cursor: pointer;
}
.atmenu button:hover,
.atmenu button.on {
  background: var(--shover);
}
.atmenu img {
  width: 1.4667rem;
  height: 1.4667rem;
  border-radius: 0.3333rem;
  object-fit: cover;
}
.clip {
  width: 2rem;
  height: 2rem;
  display: grid;
  place-items: center;
  border-radius: 0.5333rem;
  color: var(--smuted);
  background: none;
  border: none;
  cursor: pointer;
}
.clip:hover {
  background: var(--shover);
  color: var(--sfg);
}
.note {
  flex: 1;
  font-size: 0.8rem;
  color: var(--sfaint);
}
.sendbtn.busy {
  animation: pulse 1s ease-in-out infinite;
}
</style>
