<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed } from 'vue'
import { useDropdown } from '../../composables/useDropdown'
import { descending, nextSort, sortBy } from '../../utils/modelTraits'
import type { ModelSort, SortBy } from '../../utils/modelTraits'

// ⇅ beside the model list's search: its order. Default (as the provider lists them), Price (unknown prices last)
// or Name; picking the one in use again reverses it. Lit while the list is sorted, its tooltip saying how.
const sort = defineModel<ModelSort>({ required: true })

const OPTIONS: readonly { by: SortBy; label: string }[] = [
  { by: 'default', label: 'Default' },
  { by: 'price', label: 'Price' },
  { by: 'name', label: 'Name' },
]
const DIRECTION: Readonly<Record<'price' | 'name', readonly [string, string]>> = {
  price: ['cheapest first', 'priciest first'],
  name: ['A–Z', 'Z–A'],
}
const { open, root, toggle } = useDropdown()

const arrow = (by: SortBy): string =>
  by === 'default' || sortBy(sort.value) !== by ? '' : descending(sort.value) ? '↓' : '↑'
const how = (by: SortBy): string => {
  if (by === 'default') return 'As the provider lists them'
  const [up, down] = DIRECTION[by]
  return sortBy(sort.value) === by ? `Now ${descending(sort.value) ? down : up}: click to reverse` : up
}
const tip = computed(() => {
  const by = sortBy(sort.value)
  if (by === 'default') return 'Sort'
  return `Sorted by ${by}, ${DIRECTION[by][descending(sort.value) ? 1 : 0]}`
})
</script>

<template>
  <div ref="root" class="sort-menu">
    <button
      v-tip="tip"
      type="button"
      class="sort-btn"
      :class="{ on: open || sortBy(sort) !== 'default' }"
      aria-label="Sort"
      aria-haspopup="true"
      :aria-expanded="open"
      @click="toggle"
    >
      <svg class="ic"><use href="#s-sort" /></svg>
    </button>
    <div v-if="open" class="sort-pop" role="menu" aria-label="Sort">
      <button
        v-for="o in OPTIONS"
        :key="o.by"
        v-tip="how(o.by)"
        type="button"
        role="menuitemradio"
        class="sort-row"
        :class="{ on: sortBy(sort) === o.by }"
        :aria-checked="sortBy(sort) === o.by"
        @click="sort = nextSort(sort, o.by)"
      >
        <span class="tick"
          ><svg v-if="sortBy(sort) === o.by" class="ic sm"><use href="#s-check" /></svg
        ></span>
        {{ o.label }}
        <span class="arrow">{{ arrow(o.by) }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.sort-menu {
  position: relative;
  display: flex;
  align-items: center;
  margin: 0.4rem 0.4rem 0.4rem 0;
}
.sort-btn {
  display: inline-grid;
  place-items: center;
  height: 100%;
  min-height: 1.8667rem;
  padding: 0 0.6rem;
  background: none;
  border: 1px solid var(--border);
  border-radius: 66.6rem;
  color: var(--text2);
  cursor: pointer;
}
.sort-btn:hover,
.sort-btn.on {
  color: var(--text);
  border-color: var(--accent);
}
.sort-pop {
  position: absolute;
  top: calc(100% + 0.4rem);
  right: 0;
  z-index: 3;
  min-width: 10.6667rem;
  padding: 0.2667rem;
  background: var(--surface2);
  border: 1px solid var(--border);
  border-radius: 0.8rem;
  box-shadow: var(--shadow-pop);
}
.sort-row {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  width: 100%;
  padding: 0.4rem 0.5333rem;
  border: none;
  border-radius: var(--r);
  background: none;
  color: var(--sfg);
  font: inherit;
  font-size: 0.8667rem;
  text-align: left;
  cursor: pointer;
}
.sort-row:hover {
  background: var(--surface);
}
.sort-row.on {
  font-weight: 600;
}
.tick {
  display: grid;
  place-items: center;
  width: 1rem;
  color: var(--sfg);
}
.arrow {
  margin-left: auto;
  color: var(--smuted);
}
</style>
