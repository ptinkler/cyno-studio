<script setup lang="ts">
import { vTip } from '../../directives/tip'

// A short list of choices as one row of pills: one tap picks. An icon pill names itself in a tip.
export interface Pill {
  id: string
  label: string
  icon?: string | undefined
}
defineProps<{ options: readonly Pill[] }>()
const value = defineModel<string>({ required: true })
</script>

<template>
  <span class="seg pills">
    <button
      v-for="o in options"
      :key="o.id"
      v-tip="o.icon ? o.label : null"
      type="button"
      :class="{ on: value === o.id }"
      :aria-pressed="value === o.id"
      :aria-label="o.icon ? o.label : undefined"
      @click="value = o.id"
    >
      <svg v-if="o.icon" class="ic"><use :href="`#${o.icon}`" /></svg>
      <template v-else>{{ o.label }}</template>
    </button>
  </span>
</template>

<style scoped>
/* Each row fills the popover's width, so the rows line up */
.pills {
  flex: 1;
  flex-wrap: wrap;
}
.pills > button {
  flex: 1 1 auto;
  font-size: 0.8rem;
}
</style>
