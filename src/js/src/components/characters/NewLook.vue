<script setup lang="ts">
import { computed, inject, ref, watch } from 'vue'
import { vTip } from '../../directives/tip'
import type { EditorImage } from '../../composables/characterEditor'
import { composerSettingsKey, noToast, showToastKey } from '../../injection'
import type { LibraryEntry } from '../../composables/mediaApi'
import { estimateChatCost } from '../../composables/chatToolsApi'
import { pricedBy, unasked } from '../../composables/useStudioPrompt'
import type { PriceEstimate } from '../../composables/useStudioPrompt'
import { useModelName } from '../../composables/useModelName'
import { messageOf } from '../../utils/errors'
import { fmtCost } from '../../utils/format'
import { shrinkPicture } from '../../utils/shrinkPicture'
import BaseDialog from '../BaseDialog.vue'
import DropZone from '../DropZone.vue'
import MediaPicker from '../media/MediaPicker.vue'
import LookPictures from './LookPictures.vue'

// A new look: one's own pictures, all at once; or described, and made by the picked image model from the chosen look.
const props = defineProps<{
  open: boolean
  /** What it is called unless the user says otherwise. */
  suggested: string
  /** The chosen look has pictures to work from. */
  hasPictures: boolean
  /** It is being made. */
  making: boolean
}>()
const emit = defineEmits<{
  close: []
  own: [name: string, images: EditorImage[]]
  make: [look: { model: string; name: string; change: string; clothing: string | null }]
}>()

const CLOTHING_SIZE = 1536 // the longer side it is sent at
const showToast = inject(showToastKey, noToast)
const composer = inject(composerSettingsKey, null)
const modelName = useModelName()
const own = ref(true) // adding pictures, not having one made
const images = ref<EditorImage[]>([])
const name = ref('')
const change = ref('')
const clothing = ref<string | null>(null)
const pickerOpen = ref(false)
const price = ref<PriceEstimate | null>(null)

const model = computed(() => composer?.imageInfo.value)
const references = computed(() => (clothing.value ? 2 : 1))
const blocked = computed(() => {
  if (!props.hasPictures) return 'Add a picture of them to the ticked look first: the new one is made from it'
  const info = model.value
  if (!info || info.tool || !info.input_modalities.includes('image')) {
    return "Pick an image model that takes reference pictures, in a chat's side panel"
  }
  return info.max_refs && info.max_refs < references.value
    ? `${modelName(info.id)} takes one picture: remove the clothing picture, or pick another image model`
    : null
})

watch(
  () => props.open,
  open => {
    if (!open) return
    own.value = true
    images.value = []
    name.value = props.suggested
    change.value = ''
    clothing.value = null
  },
  { immediate: true },
)

let asked = 0
watch(
  () => (props.open && !own.value && !blocked.value ? ([model.value?.id ?? '', references.value] as const) : null),
  async now => {
    const mine = ++asked
    price.value = null
    if (!now) return
    const [id, count] = now
    const fixed = unasked(id)
    if (fixed !== undefined) {
      price.value = fixed
      return
    }
    const quote = await estimateChatCost({ model: id, kind: 'image', n_images: count }).catch(() => null)
    if (mine === asked && quote) price.value = pricedBy(quote)
  },
  { immediate: true },
)

async function setClothing(source: Blob | string | undefined): Promise<void> {
  if (source === undefined) return
  try {
    clothing.value = await shrinkPicture(source, CLOTHING_SIZE)
  } catch (e) {
    showToast(`Couldn't read that picture: ${messageOf(e)}`, 'error')
  }
}
const pickClothing = ([item]: readonly LibraryEntry[]): void => void setClothing(item?.url)

function make(): void {
  if (blocked.value || !change.value.trim() || !model.value) return
  emit('make', {
    model: model.value.id,
    name: name.value.trim() || props.suggested,
    change: change.value.trim(),
    clothing: clothing.value,
  })
}
</script>

<template>
  <BaseDialog :open="open" title="New look" width="32rem" @close="emit('close')">
    <div class="seg" role="group" aria-label="How to make it">
      <button type="button" :class="{ on: own }" :aria-pressed="own" @click="own = true">Add pictures</button>
      <button type="button" :class="{ on: !own }" :aria-pressed="!own" @click="own = false">Make with a model</button>
    </div>
    <label for="look-new-name">Name</label>
    <input id="look-new-name" v-model="name" maxlength="100" />
    <LookPictures v-if="own" v-model="images" />
    <template v-else>
      <label for="look-change">What changes</label>
      <textarea
        id="look-change"
        v-model="change"
        maxlength="2000"
        placeholder="Outfit, hairstyle or overall style, e.g. a long navy coat and boots, hair tied up"
      ></textarea>
      <label>Clothing picture <span class="opt">optional</span></label>
      <div v-if="clothing" class="clothing">
        <img :src="clothing" alt="Clothing" />
        <button class="btn btn-secondary btn-sm" type="button" @click="clothing = null">Remove</button>
      </div>
      <DropZone
        v-else
        accept="image/png,image/jpeg,image/webp"
        :multiple="false"
        :disabled="pickerOpen"
        compact
        library
        @files="files => setClothing(files[0])"
        @library="pickerOpen = true"
      >
        Drag & drop a picture of the clothes here
      </DropZone>
      <p class="maker" :class="{ warn: blocked }">
        <template v-if="blocked">{{ blocked }}</template>
        <template v-else>
          Made from the ticked look by {{ modelName(model?.id) }}
          <span v-if="price" v-tip="price.tip" class="price">{{
            price.usd == null ? 'No quote' : `≈ ${fmtCost(price.usd)}`
          }}</span>
        </template>
      </p>
    </template>

    <MediaPicker
      :open="pickerOpen"
      title="Clothing picture"
      :max="1"
      source="all"
      @pick="pickClothing"
      @close="pickerOpen = false"
    />
    <template #actions>
      <span class="spacer"></span>
      <button
        v-if="own"
        class="btn btn-primary"
        :disabled="making || !images.length"
        @click="emit('own', name.trim() || suggested, images)"
      >
        Add look
      </button>
      <button v-else class="btn btn-primary" :disabled="making || !!blocked || !change.trim()" @click="make">
        {{ making ? 'Making…' : 'Make look' }}
      </button>
    </template>
  </BaseDialog>
</template>

<style scoped>
.seg {
  width: max-content;
}
input,
textarea {
  width: 100%;
}
textarea {
  min-height: 5.3333rem;
}
.opt {
  font-weight: 400;
  text-transform: none;
  letter-spacing: 0;
}
.clothing {
  display: flex;
  align-items: center;
  gap: 0.6667rem;
}
.clothing img {
  width: 5.3333rem;
  height: 5.3333rem;
  object-fit: contain;
  border: 1px solid var(--sborder);
  border-radius: var(--r-sm);
  background: var(--spanel2);
}
.maker {
  font-size: 0.8rem;
  color: var(--smuted);
}
.maker.warn {
  color: var(--swarn);
}
.price {
  color: var(--saccent);
}
</style>
