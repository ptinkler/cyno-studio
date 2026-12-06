<script setup lang="ts">
// One line of a filter popover: what it filters on, and the control for it
defineProps<{ label: string }>()
</script>

<template>
  <div class="frow" role="group" :aria-label="label">
    <span class="flabel">{{ label }}</span>
    <div class="fctl"><slot></slot></div>
  </div>
</template>

<style scoped>
.frow {
  display: grid;
  grid-template-columns: 4.5rem minmax(0, 1fr);
  align-items: center;
  gap: 0.8rem;
  min-height: 2rem;
  font-size: 0.8667rem;
}
.flabel {
  color: var(--smuted);
  font-weight: 400;
  text-transform: none;
  letter-spacing: normal;
}
.fctl {
  display: flex;
  min-width: 0;
}
</style>
