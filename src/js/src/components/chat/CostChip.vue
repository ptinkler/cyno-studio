<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed, ref } from 'vue'
import { costRows, fmtCost } from '../../utils/format'
import type { CostRow, Words } from '../../utils/format'

// A reply's one cost. Hovering (or focusing, or tapping) it opens what the cost is made of.
const props = defineProps<{
  total: number
  media: readonly {
    model?: string | null
    cost?: number | null
    credits?: number | null
    status?: string | null
    versions?: readonly { cost?: number | null; credits?: number | null; status?: string | null }[] | null
  }[]
  words?: Words | undefined
}>()

const open = ref(false)
const rows = computed<CostRow[]>(() => costRows(props.total, props.media, props.words))
</script>

<template>
  <span
    class="cost"
    @mouseenter="open = true"
    @mouseleave="open = false"
    @focusin="open = true"
    @focusout="open = false"
  >
    <button type="button" class="chip-btn" :aria-expanded="open" aria-label="Cost breakdown" @click="open = !open">
      {{ fmtCost(total) }}
    </button>
    <div v-if="open" class="pop" role="tooltip">
      <div class="pop-title">Cost of this reply</div>
      <div v-for="row in rows" :key="row.label + row.value" class="pop-row">
        <span v-tip="row.label" class="pop-label">{{ row.label }}</span>
        <span class="pop-value">{{ row.value }}</span>
      </div>
      <div class="pop-row pop-total">
        <span>Total</span>
        <span class="pop-value">{{ fmtCost(total) }}</span>
      </div>
    </div>
  </span>
</template>

<style scoped>
.cost {
  position: relative;
  display: inline-flex;
}
.chip-btn {
  padding: 0;
  border: none;
  background: none;
  color: inherit;
  font: inherit;
  font-variant-numeric: tabular-nums;
  cursor: help;
}
.chip-btn:hover,
.chip-btn:focus-visible,
.chip-btn[aria-expanded='true'] {
  color: var(--sfg);
}
/* Opens upward from the cost's left edge, over what is above the row */
.pop {
  position: absolute;
  left: 0;
  bottom: calc(100% + 0.4rem);
  z-index: var(--z-popover);
  width: max-content;
  min-width: 14rem;
  max-width: 21.3333rem;
  padding: 0.5333rem 0.8rem 0.6667rem;
  font-size: 0.8rem;
}
.pop-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 1.0667rem;
  padding: 2px 0;
  color: var(--smuted);
}
.pop-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pop-value {
  color: var(--sfg);
  font-variant-numeric: tabular-nums;
  text-align: right;
}
.pop-total {
  margin-top: 0.2667rem;
  padding-top: 0.4rem;
  border-top: 1px solid var(--sborder);
  color: var(--sfg);
  font-weight: 600;
}
</style>
