<script setup lang="ts">
import InspectorSection from './InspectorSection.vue'
import VideoModeField from './VideoModeField.vue'
import CameraAngleField from './CameraAngleField.vue'
import SeedField from './SeedField.vue'
import PickMenu from '../PickMenu.vue'
import { withDefault } from '../../utils/pickOptions'
import { vTip } from '../../directives/tip'
import { computed } from 'vue'
import { composerSettingsKey, injectRequired } from '../../injection'

const {
  imageOpts,
  videoOpts,
  imageRatioOptions,
  imageResOptions,
  videoRatioOptions,
  videoResOptions,
  durationOptions,
  showImageOpts,
  showVideoOpts,
  videoInfo,
  imageInfo,
  imageShowsRatio,
  videoShowsRatio,
  videoShowsDuration,
  clipDuration,
} = injectRequired(composerSettingsKey)

// Duration: Auto ('' — the clip's length for reference-to-video, else the
// model's default) or a hand-picked length on the slider.
const isAuto = computed(() => videoOpts.duration === '')
const lastIndex = computed(() => durationOptions.value.length - 1)
const durIndex = computed(() => Math.max(durationOptions.value.indexOf(Number(videoOpts.duration)), 0))
const fillPct = computed(() => (lastIndex.value > 0 ? (durIndex.value / lastIndex.value) * 100 : 0))
const durText = computed(() => {
  if (!isAuto.value) return `${String(videoOpts.duration)}s`
  return clipDuration.value ? `${String(clipDuration.value)}s from clip` : 'default'
})
function setAuto(auto: boolean): void {
  if (auto === isAuto.value) return
  videoOpts.duration = auto ? '' : (clipDuration.value ?? durationOptions.value[0] ?? '')
}
function onDuration(event: Event): void {
  if (!(event.target instanceof HTMLInputElement)) return
  videoOpts.duration = durationOptions.value[Number(event.target.value)] ?? ''
}
</script>

<template>
  <InspectorSection v-if="showImageOpts" title="Image options">
    <div class="olist">
      <label v-if="imageShowsRatio" class="ofield">
        <span>Ratio</span>
        <PickMenu
          v-model="imageOpts.aspect_ratio"
          bare
          label="Ratio"
          :options="withDefault('Auto', imageRatioOptions)"
        />
      </label>
      <label class="ofield">
        <span>Resolution</span>
        <PickMenu
          v-model="imageOpts.resolution"
          bare
          label="Resolution"
          :options="withDefault('Model default', imageResOptions)"
        />
      </label>
      <label v-if="imageInfo?.qualities?.length" class="ofield">
        <span>Quality</span>
        <PickMenu
          v-model="imageOpts.quality"
          bare
          label="Quality"
          :options="withDefault('Model default', imageInfo.qualities)"
        />
      </label>
      <label v-if="imageInfo?.modes?.length" class="ofield">
        <span>Mode</span>
        <PickMenu v-model="imageOpts.mode" bare label="Mode" :options="withDefault('Model default', imageInfo.modes)" />
      </label>
      <SeedField v-if="imageInfo?.seed" v-model="imageOpts.seed" />
    </div>
    <CameraAngleField />
  </InspectorSection>

  <InspectorSection v-if="showVideoOpts" title="Video options">
    <div class="olist">
      <label v-if="videoShowsRatio" class="ofield">
        <span>Ratio</span>
        <PickMenu
          v-model="videoOpts.aspect_ratio"
          bare
          label="Ratio"
          :options="withDefault('Auto', videoRatioOptions)"
        />
      </label>
      <label class="ofield">
        <span>Resolution</span>
        <PickMenu
          v-model="videoOpts.resolution"
          bare
          label="Resolution"
          :options="withDefault('Model default', videoResOptions)"
        />
      </label>
      <VideoModeField />
      <SeedField v-if="videoInfo?.seed" v-model="videoOpts.seed" />
      <div class="ofield">
        <span v-tip="videoInfo?.generate_audio ? '' : 'This model decides its own audio'">Audio</span>
        <div v-if="videoInfo?.generate_audio" class="seg" role="group" aria-label="Generate audio">
          <button :class="{ on: videoOpts.generate_audio }" @click="videoOpts.generate_audio = true">On</button>
          <button :class="{ on: !videoOpts.generate_audio }" @click="videoOpts.generate_audio = false">Off</button>
        </div>
        <span v-else class="dval hint">Model default</span>
      </div>
      <div v-if="videoShowsDuration && durationOptions.length" class="ofield">
        <span>Length</span>
        <span v-if="isAuto" class="dval hint">{{ durText }}</span>
        <div class="seg" role="group" aria-label="Length mode">
          <button :class="{ on: isAuto }" @click="setAuto(true)">Auto</button>
          <button :class="{ on: !isAuto }" @click="setAuto(false)">Custom</button>
        </div>
      </div>
      <div v-if="videoShowsDuration && durationOptions.length && !isAuto" class="slide">
        <input
          type="range"
          class="srange"
          min="0"
          :max="lastIndex"
          step="1"
          :value="durIndex"
          :style="{ '--fill': fillPct + '%' }"
          aria-label="Length in seconds"
          @input="onDuration"
        />
        <span class="dval">{{ durText }}</span>
      </div>
    </div>
  </InspectorSection>
</template>

<style scoped>
/* The length's slider belongs to the row above it: no line between them */
.slide {
  display: flex;
  align-items: center;
  gap: 0.6667rem;
  padding: 0 0.6667rem 0.4rem;
}
.dval {
  min-width: 2.2rem;
  text-align: right;
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--saccent);
  font-variant-numeric: tabular-nums;
}
.dval.hint {
  margin-left: auto;
  white-space: nowrap;
  font-weight: 400;
  color: var(--smuted);
}
</style>
