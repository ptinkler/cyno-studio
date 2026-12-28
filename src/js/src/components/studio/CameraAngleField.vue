<script setup lang="ts">
import SliderRow from './SliderRow.vue'
import PickMenu from '../PickMenu.vue'
import { withDefault } from '../../utils/pickOptions'
import { computed } from 'vue'
import { composerSettingsKey, injectRequired } from '../../injection'

// Pollo's Camera Angle tool: where the camera moves to, around and above the picture's subject.
// Each move left unset (null) is Pollo's default.
const { imageOpts, imageInfo } = injectRequired(composerSettingsKey)
const shown = computed(() => imageInfo.value?.tool === 'camera')

const SIDES: Readonly<Record<number, string>> = { 0: 'front', 90: 'right side', 180: 'back', 270: 'left side' }
const AZIMUTHS = Array.from({ length: 12 }, (_, i) => i * 30)
const angleLabel = (deg: number): string => `${String(deg)}°${SIDES[deg] ? ` (${SIDES[deg]})` : ''}`

// '' in the menu is Pollo's default
const azimuth = computed({
  get: () => imageOpts.azimuth ?? '',
  set: (value: number | '') => {
    imageOpts.azimuth = value === '' ? null : value
  },
})
const angles = withDefault('Model default', AZIMUTHS, angleLabel)
const degrees = (v: number): string => `${v > 0 ? '+' : ''}${String(v)}°`
const times = (v: number): string => String(v)
const moved = computed(() => [imageOpts.azimuth, imageOpts.elevation, imageOpts.zoom].some(v => v !== null))
function reset(): void {
  Object.assign(imageOpts, { azimuth: null, elevation: null, zoom: null })
}
</script>

<template>
  <div v-if="shown" class="camera">
    <div class="chead">
      <span class="fcap">Camera</span>
      <button v-if="moved" class="linkbtn" @click="reset">Reset</button>
    </div>
    <label class="ofield">
      <span>Around</span>
      <PickMenu v-model="azimuth" bare label="Around" :options="angles" />
    </label>
    <SliderRow
      v-model="imageOpts.elevation"
      label="Height"
      :min="-30"
      :max="30"
      :step="5"
      :rest="0"
      :format="degrees"
    />
    <SliderRow v-model="imageOpts.zoom" label="Zoom" :min="0" :max="10" :step="1" :rest="0" :format="times" />
  </div>
</template>

<style scoped>
.camera {
  margin-top: 0.5333rem;
  padding-bottom: 0.2667rem;
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  background: var(--spanel2);
}
.chead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.3333rem 0.6667rem 0;
}
</style>
