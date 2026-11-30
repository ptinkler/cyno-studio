<script setup lang="ts">
import type { RedoChoice } from '../../composables/studioTypes'

// The shape, size and length a picture or video is remade at, from what its model takes. Starts on what the card
// was made with; '' is the model's default.

const props = defineProps<{
  ratios: readonly string[]
  resolutions: readonly string[]
  durations: readonly number[]
}>()
const choice = defineModel<RedoChoice>({ required: true })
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
    <label v-if="props.durations.length">
      <span>Length</span>
      <select v-model="choice.duration">
        <option value="">Default</option>
        <option v-for="d in props.durations" :key="d" :value="d">{{ d }}s</option>
      </select>
    </label>
  </div>
</template>

<style scoped>
.redo-opts {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5333rem;
}
label {
  display: flex;
  align-items: center;
  gap: 0.3rem;
  color: var(--smuted);
  font-size: 0.8rem;
}
select {
  padding: 0.2rem 0.4rem;
  font-size: 0.8rem;
}
</style>
