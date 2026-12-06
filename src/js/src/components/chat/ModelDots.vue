<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Badge } from '../../utils/modelBadges'
import ModelBadge from './ModelBadge.vue'

// A model's capabilities as a row of coloured dots, packed to the right. Hovering (or focusing) the row of dots opens
// the same capabilities as coloured pills with their full names; it's placed on the page, so the list's scrolling
// doesn't clip it.
const props = defineProps<{ badges: readonly Badge[] }>()

// Pills say the full name: a capability's label, or the flag's own word (Uncensored, Private…)
const pills = computed(() => props.badges.map(b => ({ ...b, t: b.slug ? b.title : b.t })))

// Two rows once there are more than two, split evenly (4 is 2 + 2, 5 is 3 + 2): wider than tall, never one long
// line. Each row lines up on the right, under the dots.
const rows = computed(() => {
  const n = pills.value.length
  const first = n <= 2 ? n : Math.ceil(n / 2)
  return [pills.value.slice(0, first), pills.value.slice(first)].filter(r => r.length)
})

// Placed from the page's right edge, so it can spread sideways (a row or two of pills, not a column)
const peek = ref<{ right: number; top: number } | null>(null)
function open(event: Event): void {
  if (!(event.currentTarget instanceof HTMLElement) || !props.badges.length) return
  const r = event.currentTarget.getBoundingClientRect()
  peek.value = { right: document.documentElement.clientWidth - r.right, top: r.bottom }
}
</script>

<template>
  <span
    class="dots"
    :tabindex="badges.length ? 0 : undefined"
    :aria-label="badges.length ? pills.map(p => p.t).join(', ') : undefined"
    @mouseenter="open"
    @focus="open"
    @mouseleave="peek = null"
    @blur="peek = null"
  >
    <ModelBadge v-for="b in badges" :key="b.t" :badge="b" dot />
  </span>
  <Teleport to="body">
    <div v-if="peek" class="pop dots-peek" role="tooltip" :style="{ right: `${peek.right}px`, top: `${peek.top}px` }">
      <div v-for="(row, i) in rows" :key="i" class="peek-row">
        <ModelBadge v-for="b in row" :key="b.t" :badge="b" />
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.dots {
  display: inline-flex;
  align-items: center;
  gap: 0.3333rem;
  padding: 0.1333rem 0;
  border-radius: 66.6rem;
  cursor: default;
}
/* Opens below the dots, its right edge at theirs */
.dots-peek {
  position: fixed;
  z-index: var(--z-modal);
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 0.2667rem;
  width: max-content;
  max-width: 90vw;
  margin-top: 0.2667rem;
  padding: 0.4rem;
  pointer-events: none;
}
.peek-row {
  display: flex;
  gap: 0.2667rem;
}
</style>
