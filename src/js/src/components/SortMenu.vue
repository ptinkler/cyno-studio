<script setup lang="ts">
import { vTip } from '../directives/tip'
import { computed } from 'vue'
import { useDropdown } from '../composables/useDropdown'

/** One order the menu offers: `first` is the way it starts, `words` say each way ([ascending, descending]). */
export interface SortOption {
  by: string
  label: string
  first?: 'asc' | 'desc' | undefined
  words?: readonly [string, string] | undefined
}

// ⇅ beside a list's search: its order. The value is "<by>-asc", "<by>-desc", or "default" (an option with no
// direction); picking the order in use again reverses it. Lit while the list isn't in its resting order, its
// tooltip saying how it's sorted.
const props = withDefaults(
  defineProps<{
    options: readonly SortOption[]
    resting?: string | undefined
    /** Square, like the toolbar buttons beside it (else a round pill, as beside a search box). */
    boxed?: boolean | undefined
  }>(),
  { resting: 'default', boxed: false },
)
const sort = defineModel<string>({ required: true })

const byOf = (value: string): string => (value === 'default' ? 'default' : value.slice(0, value.lastIndexOf('-')))
const isDesc = (value: string): boolean => value.endsWith('-desc')
function next(o: SortOption): string {
  if (o.by === 'default') return 'default'
  if (byOf(sort.value) !== o.by) return `${o.by}-${o.first ?? 'asc'}`
  return `${o.by}-${isDesc(sort.value) ? 'asc' : 'desc'}`
}
const { open, root, toggle } = useDropdown()

const arrow = (o: SortOption): string =>
  o.by === 'default' || byOf(sort.value) !== o.by ? '' : isDesc(sort.value) ? '↓' : '↑'
const tip = computed(() => {
  const o = props.options.find(x => x.by === byOf(sort.value))
  if (!o?.words) return 'Sort'
  return `Sorted by ${o.label.toLowerCase()}, ${o.words[isDesc(sort.value) ? 1 : 0]}`
})
</script>

<template>
  <div ref="root" class="sort-menu">
    <button
      v-tip="tip"
      type="button"
      class="sort-btn"
      :class="{ on: open || sort !== props.resting, 'iconbtn boxed': props.boxed }"
      aria-label="Sort"
      aria-haspopup="true"
      :aria-expanded="open"
      @click="toggle"
    >
      <svg class="ic"><use href="#s-sort" /></svg>
    </button>
    <div v-if="open" class="sort-pop" role="menu" aria-label="Sort">
      <button
        v-for="o in props.options"
        :key="o.by"
        type="button"
        role="menuitemradio"
        class="sort-row"
        :class="{ on: byOf(sort) === o.by }"
        :aria-checked="byOf(sort) === o.by"
        @click="sort = next(o)"
      >
        <span class="tick"
          ><svg v-if="byOf(sort) === o.by" class="ic sm"><use href="#s-check" /></svg
        ></span>
        {{ o.label }}
        <span class="arrow">{{ arrow(o) }}</span>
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
.sort-menu:has(.iconbtn) {
  margin: 0;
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
.sort-btn.iconbtn {
  width: 2.1333rem;
  height: 2.1333rem;
  min-height: 0;
  padding: 0;
  border-radius: var(--r);
  border-color: var(--sborder);
  background: var(--spanel2);
  color: var(--smuted);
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
