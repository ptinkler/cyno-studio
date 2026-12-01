<script setup lang="ts">
import { computed } from 'vue'

// One labelled slider in an inspector card: name, slider, value. The value always shows; unset (null) sits at the
// model's default and is marked so.
const props = defineProps<{
  label: string
  min: number
  max: number
  step: number
  /** Where the slider rests while unset. */
  rest: number
  /** The value as words, e.g. "1.2×". */
  format: (value: number) => string
}>()
const value = defineModel<number | null>({ required: true })

const shown = computed(() => value.value ?? props.rest)
const fill = computed(() => `${String(((shown.value - props.min) / (props.max - props.min)) * 100)}%`)
function onInput(event: Event): void {
  if (event.target instanceof HTMLInputElement) value.value = Number(event.target.value)
}
</script>

<template>
  <div class="srow">
    <span class="slabel">{{ label }}</span>
    <input
      type="range"
      class="srange"
      :min="min"
      :max="max"
      :step="step"
      :value="shown"
      :style="{ '--fill': fill }"
      :aria-label="label"
      :aria-valuetext="value === null ? `${format(shown)} (default)` : format(value)"
      @input="onInput"
    />
    <span class="sval" :class="{ unset: value === null }"
      >{{ format(shown) }}<span v-if="value === null" class="sdef">default</span></span
    >
  </div>
</template>

<style scoped>
.srow {
  display: grid;
  grid-template-columns: 3.6rem 1fr 5.6rem;
  align-items: center;
  gap: 0.6667rem;
  min-height: 2.1333rem;
  padding: 0 0.6667rem;
}
.slabel {
  font-size: 0.8rem;
  color: var(--smuted);
}
.sval {
  text-align: right;
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--saccent);
  font-variant-numeric: tabular-nums;
}
.sval.unset {
  color: var(--smuted);
}
.sdef {
  margin-left: 0.3333rem;
  font-weight: 400;
  color: var(--sfaint);
}
</style>
