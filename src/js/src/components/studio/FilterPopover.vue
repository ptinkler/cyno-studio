<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { vTip } from '../../directives/tip'

// The one Filter button of a page: a count of the filters switched on, and a popover of FilterRows (the slot)
defineProps<{ active: number }>()
const emit = defineEmits<{ clear: [] }>()

const open = ref(false)
const root = ref<HTMLElement | null>(null)

function onOutside(event: PointerEvent): void {
  if (open.value && !root.value?.contains(event.target as Node)) open.value = false
}
function onKey(event: KeyboardEvent): void {
  if (event.key === 'Escape') open.value = false
}
onMounted(() => {
  document.addEventListener('pointerdown', onOutside)
  document.addEventListener('keydown', onKey)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onOutside)
  document.removeEventListener('keydown', onKey)
})
</script>

<template>
  <div ref="root" class="gfilters">
    <button
      v-tip="'Filter'"
      class="iconbtn boxed"
      :class="{ active: active > 0 || open }"
      aria-label="Filter"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click="open = !open"
    >
      <svg class="ic"><use href="#s-filter" /></svg>
      <span v-if="active" class="nbadge gbadge">{{ active }}</span>
    </button>
    <div v-if="open" class="pop gpop" role="dialog" aria-label="Filters">
      <slot></slot>
      <button v-if="active" class="linkbtn gclear" @click="emit('clear')">Clear filters</button>
    </div>
  </div>
</template>

<style scoped>
.gfilters {
  position: relative;
}
.gfilters .iconbtn {
  position: relative;
}
.gfilters .iconbtn.active {
  color: var(--saccent);
  border-color: var(--saccent);
}
.gpop {
  position: absolute;
  top: calc(100% + 0.4rem);
  right: 0;
  z-index: var(--z-popover);
  min-width: 18rem;
  width: max-content;
  max-width: min(34rem, calc(100vw - 2rem));
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  padding: 0.6rem 0.8rem;
}
/* Where it sits (its look is the shared .linkbtn) */
.gclear {
  align-self: flex-end;
  margin-top: 0.2rem;
}
</style>
