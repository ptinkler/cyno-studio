<script setup lang="ts">
import { computed } from 'vue'

// A model's seed: blank is a new random one each time; a number repeats a result
const seed = defineModel<number | null>({ required: true })
const text = computed({
  get: () => (seed.value === null ? '' : String(seed.value)),
  // a number input's v-model hands over a number, or '' when cleared
  set: (value: string | number) => {
    const n = Number(value)
    seed.value = String(value).trim() === '' || !Number.isInteger(n) || n < 0 ? null : n
  },
})
</script>

<template>
  <div class="orow">
    <label class="ifield">
      <span class="fcap">Seed</span>
      <input v-model="text" type="number" min="0" step="1" inputmode="numeric" placeholder="Random" />
    </label>
  </div>
</template>

<style scoped>
.orow {
  margin-top: 0.5333rem;
}
</style>
