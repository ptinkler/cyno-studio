<script setup lang="ts">
import { computed } from 'vue'
import type { RedoChoice } from '../../composables/studioTypes'

// The shape, size and length a picture or video is remade at, from what its model takes. Starts on what the card
// was made with; '' is the model's default.

const props = defineProps<{
  ratios: readonly string[]
  resolutions: readonly string[]
  durations: readonly number[]
}>()
const choice = defineModel<RedoChoice>({ required: true })

// Length is a slider over the lengths the model takes (the arrow keys step it); until it's moved it's the default
const lengthAt = computed(() => (choice.value.duration === '' ? -1 : props.durations.indexOf(choice.value.duration)))
const lengthText = computed(() => (lengthAt.value < 0 ? 'default' : `${String(choice.value.duration)}s`))
function onLength(event: Event): void {
  if (!(event.target instanceof HTMLInputElement)) return
  choice.value = { ...choice.value, duration: props.durations[Number(event.target.value)] ?? '' }
}
</script>

<template>
  <div v-if="props.ratios.length || props.resolutions.length || props.durations.length" class="redo-opts">
    <label v-if="props.ratios.length">
      <span>Ratio</span>
      <select v-model="choice.aspect_ratio">
        <option value="">Default</option>
        <option v-for="r in props.ratios" :key="r" :value="r">{{ r }}</option>
      </select>
    </label>
    <label v-if="props.resolutions.length">
      <span>Resolution</span>
      <select v-model="choice.resolution">
        <option value="">Default</option>
        <option v-for="r in props.resolutions" :key="r" :value="r">{{ r }}</option>
      </select>
    </label>
    <label v-if="props.durations.length" class="length">
      <span>Length</span>
      <input
        type="range"
        min="0"
        :max="props.durations.length - 1"
        :value="Math.max(0, lengthAt)"
        :aria-valuetext="lengthText"
        @input="onLength"
      />
      <span class="value">{{ lengthText }}</span>
    </label>
  </div>
</template>

<style scoped>
/* Small pills in the box's bottom row: what it's called, then its value */
.redo-opts {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}
label {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  height: 2rem;
  padding: 0 0.6667rem;
  border: 1px solid var(--sborder);
  border-radius: 66.6rem;
  background: var(--sbg);
  color: var(--sfaint);
  font-size: 0.8rem;
  font-weight: 400;
  text-transform: none;
  letter-spacing: normal;
}
select {
  padding: 0;
  border: none;
  background: transparent;
  color: var(--sfg);
  font: inherit;
  font-size: 0.8rem;
  cursor: pointer;
  box-shadow: none;
}
.length input {
  width: 6rem;
  accent-color: var(--sfg);
}
.length .value {
  min-width: 2.6rem;
  color: var(--sfg);
  font-variant-numeric: tabular-nums;
}
</style>
