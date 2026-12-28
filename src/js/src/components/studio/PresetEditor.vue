<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { composerSettingsKey, chatModelsKey, injectRequired } from '../../injection'
import type { Snapshot, StoredPreset } from '../../composables/composerPresets'
import BaseDialog from '../BaseDialog.vue'
import PickMenu from '../PickMenu.vue'
import ModelPicker from '../chat/ModelPicker.vue'
import { confirmDialog } from '../../composables/useDialog'
import { MODES } from '../../composables/useComposerSettings'
import { dropUnsupported, withoutAuto } from '../../composables/composerOptions'
import { withDefault } from '../../utils/pickOptions'

const props = withDefaults(
  defineProps<{
    open?: boolean | undefined
    /** null = a new one. */
    preset?: StoredPreset | null | undefined
  }>(),
  { open: false, preset: null },
)
const emit = defineEmits<{ close: [] }>()
const { snapshot, savePreset, updatePreset, deletePreset, loadPreset } = injectRequired(composerSettingsKey)
const models = injectRequired(chatModelsKey)

// Reactive state can't go through structuredClone, so a plain JSON round trip copies the settings
const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T
const settingsOf = (src: Snapshot): Snapshot =>
  clone({
    mode: src.mode,
    models: src.models,
    imageOpts: src.imageOpts,
    videoOpts: src.videoOpts,
    audioOpts: src.audioOpts,
  })

const name = ref('')
const d = reactive<Snapshot>(settingsOf(snapshot()))
const nameInput = ref<HTMLInputElement | null>(null)
const isNew = computed(() => !props.preset)

function fill(src: Snapshot): void {
  Object.assign(d, settingsOf(src))
}
watch(
  () => props.open,
  async open => {
    if (!open) return
    name.value = props.preset?.name ?? ''
    fill(props.preset ?? snapshot())
    await nextTick()
    nameInput.value?.focus()
  },
)

// What the picked image / video model offers
const imageInfo = computed(() => models.image.find(m => m.id === d.models.image))
const videoInfo = computed(() => models.video.find(m => m.id === d.models.video))
const imageRatios = computed(() => withoutAuto(imageInfo.value?.aspect_ratios))
const imageResolutions = computed(() => imageInfo.value?.resolutions ?? [])
const videoRatios = computed(() => withoutAuto(videoInfo.value?.aspect_ratios))
const videoResolutions = computed(() => videoInfo.value?.resolutions ?? [])
const videoLengths = computed(() => videoInfo.value?.durations ?? [])

// Picks the model doesn't offer (it was changed, or an old preset holds them) go back to the default
watch([imageInfo, () => ({ ...d.imageOpts })], ([info]) => {
  if (info) dropUnsupported(d.imageOpts, imageRatios.value, imageResolutions.value)
})
watch([videoInfo, () => ({ ...d.videoOpts })], ([info]) => {
  if (info) dropUnsupported(d.videoOpts, videoRatios.value, videoResolutions.value, videoLengths.value)
})

const MODE_OPTIONS = MODES.map(m => ({ value: m.id, label: m.label }))
const AUDIO_OPTIONS = [
  { value: true, label: 'Audio: on' },
  { value: false, label: 'Audio: off' },
]
// A stored length can be text
const videoLength = computed({
  get: () => (d.videoOpts.duration === '' ? '' : Number(d.videoOpts.duration)),
  set: (value: number | '') => {
    d.videoOpts.duration = value
  },
})
const seconds = (n: number): string => `${String(n)}s`

function save(): void {
  const trimmed = name.value.trim()
  if (!trimmed) return
  const data = settingsOf(d)
  if (props.preset) updatePreset(props.preset.id, { name: trimmed, ...data })
  else savePreset(trimmed, data)
  emit('close')
}
async function remove(): Promise<void> {
  const { preset } = props
  if (!preset) return
  const ok = await confirmDialog({ title: `Delete “${preset.name}”?`, confirmLabel: 'Delete', danger: true })
  if (!ok) return
  deletePreset(preset.id)
  emit('close')
}
async function load(): Promise<void> {
  if (props.preset) await loadPreset(props.preset)
  emit('close')
}
</script>

<template>
  <BaseDialog
    :open="open"
    :title="props.preset ? props.preset.name : 'New preset'"
    label="Preset"
    width="34.6667rem"
    @close="emit('close')"
  >
    <p class="sub">
      A saved set of models and media options, loaded in one click from the Presets box above the models.
      {{ isNew ? 'It starts from your current setup — change anything below.' : '' }}
    </p>

    <label for="preset-name">Name</label>
    <input
      id="preset-name"
      ref="nameInput"
      v-model="name"
      maxlength="60"
      placeholder="e.g. Recast – Seedance 2.5"
      @keydown.enter="save"
    />

    <label>Mode</label>
    <PickMenu v-model="d.mode" label="Mode" :options="MODE_OPTIONS" />

    <label>Models</label>
    <div class="pickers">
      <ModelPicker v-model="d.models.text" :models="models.text" label="Chat" kind="text" :allow-none="false" />
      <ModelPicker v-model="d.models.image" :models="models.image" label="Image" kind="image" />
      <ModelPicker v-model="d.models.video" :models="models.video" label="Video" kind="video" />
      <ModelPicker v-model="d.models.audio" :models="models.audio" label="Audio" kind="audio" />
    </div>

    <label>Image options</label>
    <div class="row">
      <PickMenu
        v-model="d.imageOpts.aspect_ratio"
        label="Image ratio"
        :options="withDefault('Ratio: auto', imageRatios)"
        :disabled="!imageRatios.length"
      />
      <PickMenu
        v-model="d.imageOpts.resolution"
        label="Image resolution"
        :options="withDefault('Res: default', imageResolutions)"
        :disabled="!imageResolutions.length"
      />
    </div>

    <label>Video options</label>
    <div class="row">
      <PickMenu
        v-model="d.videoOpts.aspect_ratio"
        label="Video ratio"
        :options="withDefault('Ratio: auto', videoRatios)"
        :disabled="!videoRatios.length"
      />
      <PickMenu
        v-model="d.videoOpts.resolution"
        label="Video resolution"
        :options="withDefault('Res: default', videoResolutions)"
        :disabled="!videoResolutions.length"
      />
    </div>
    <div class="row">
      <PickMenu
        v-model="videoLength"
        label="Video length"
        :options="withDefault('Length: auto', videoLengths, seconds)"
        :disabled="!videoLengths.length"
      />
      <PickMenu
        v-model="d.videoOpts.generate_audio"
        label="Video audio"
        :options="AUDIO_OPTIONS"
        :disabled="!videoInfo?.generate_audio"
      />
    </div>

    <button v-if="!isNew" type="button" class="btn btn-secondary replace" @click="fill(snapshot())">
      Replace with the current setup
    </button>

    <template #actions>
      <button v-if="!isNew" class="btn btn-danger" @click="remove">Delete</button>
      <button v-if="!isNew" class="btn btn-secondary" @click="load">Load</button>
      <span class="spacer"></span>
      <button class="btn btn-secondary" @click="emit('close')">Cancel</button>
      <button class="btn btn-primary" :disabled="!name.trim()" @click="save">{{ isNew ? 'Create' : 'Save' }}</button>
    </template>
  </BaseDialog>
</template>

<style scoped>
.sub {
  font-size: 0.8rem;
  color: var(--smuted);
  margin-bottom: 0.5333rem;
  line-height: 1.45;
}
label {
  margin-top: 0.2667rem;
}
input {
  width: 100%;
}
.pickers {
  display: flex;
  flex-direction: column;
  gap: 0.5333rem;
}
.row {
  display: flex;
  gap: 0.5333rem;
}
.row > * {
  flex: 1;
  min-width: 0;
}
.replace {
  align-self: flex-start;
}
</style>
