<script setup lang="ts">
import { computed } from 'vue'

// One labelled slider in an inspector card: name, slider, value. A notch under the track marks the model's default,
// where an unset (null) value rests.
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
const pct = (v: number): string => `${String(((v - props.min) / (props.max - props.min)) * 100)}%`
const fill = computed(() => pct(shown.value))
function onInput(event: Event): void {
  if (event.target instanceof HTMLInputElement) value.value = Number(event.target.value)
}
</script>

<template>
  <div class="srow">
    <span class="slabel">{{ label }}</span>
    <span class="strack">
      <span class="notch" :style="{ '--at': pct(rest) }" aria-hidden="true"></span>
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
    </span>
    <span class="sval" :class="{ unset: value === null }">{{ format(shown) }}</span>
  </div>
</template>

<style scoped>
.srow {
  display: grid;
  grid-template-columns: 3.6rem 1fr 3.2rem;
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
/* The default's notch: under the thumb's centre at that value (the thumb travels inside the track's width) */
.strack {
  position: relative;
  display: flex;
  min-width: 0;
}
.notch {
  position: absolute;
  top: calc(50% + 0.5333rem);
  left: calc(0.4667rem + (100% - 0.9333rem) * var(--at) / 100%);
  width: 2px;
  height: 0.4rem;
  margin-left: -1px;
  border-radius: 1px;
  background: var(--sfaint);
  pointer-events: none;
}
</style>
