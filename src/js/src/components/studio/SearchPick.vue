<script setup lang="ts">
import { computed, ref } from 'vue'

// A long list to pick one from: it shows the choice; type to narrow the list, arrows and Enter (or a click) pick.
export interface SearchOption {
  id: string
  label: string
}
const props = defineProps<{ options: readonly SearchOption[]; label: string }>()
const value = defineModel<string>({ required: true })

const input = ref<HTMLInputElement | null>(null)
const open = ref(false)
const text = ref('')
const at = ref(0)
const chosen = computed(() => props.options.find(o => o.id === value.value)?.label ?? '')
const shown = computed(() => {
  const t = text.value.trim().toLowerCase()
  return t ? props.options.filter(o => o.label.toLowerCase().includes(t)) : props.options
})

function start(): void {
  text.value = ''
  at.value = Math.max(
    props.options.findIndex(o => o.id === value.value),
    0,
  )
  open.value = true
}
function pick(option: SearchOption | undefined): void {
  if (option) value.value = option.id
  open.value = false
  input.value?.blur()
}
function typed(event: Event): void {
  text.value = (event.target as HTMLInputElement).value
  at.value = 0
  open.value = true
}
function onKey(event: KeyboardEvent): void {
  const last = shown.value.length - 1
  if (event.key === 'ArrowDown') at.value = Math.min(at.value + 1, last)
  else if (event.key === 'ArrowUp') at.value = Math.max(at.value - 1, 0)
  else if (event.key === 'Enter') pick(shown.value[at.value])
  else if (event.key === 'Escape' && open.value) open.value = false
  else return
  event.preventDefault()
  event.stopPropagation()
}
</script>

<template>
  <div class="spick">
    <input
      ref="input"
      role="combobox"
      :aria-label="label"
      :aria-expanded="open"
      aria-autocomplete="list"
      :value="open ? text : chosen"
      :placeholder="chosen"
      @focus="start"
      @click="open || start()"
      @input="typed"
      @keydown="onKey"
      @blur="open = false"
    />
    <svg class="ic chev" aria-hidden="true"><use href="#s-down" /></svg>
    <ul v-if="open" class="pop slist" role="listbox" :aria-label="label">
      <li
        v-for="(o, i) in shown"
        :key="o.id"
        role="option"
        :aria-selected="o.id === value"
        :class="{ at: i === at, on: o.id === value }"
        @mousedown.prevent="pick(o)"
        @mousemove="at = i"
      >
        {{ o.label }}
      </li>
      <li v-if="!shown.length" class="none">No match</li>
    </ul>
  </div>
</template>

<style scoped>
.spick {
  position: relative;
  width: 100%;
}
.spick input {
  width: 100%;
  padding-right: 1.8rem;
  cursor: pointer;
}
.spick input:focus {
  cursor: text;
}
.chev {
  position: absolute;
  right: 0.5rem;
  top: 50%;
  width: 0.9rem;
  height: 0.9rem;
  transform: translateY(-50%);
  color: var(--smuted);
  pointer-events: none;
}
.slist {
  position: absolute;
  top: calc(100% + 0.2rem);
  left: 0;
  right: 0;
  z-index: var(--z-popover);
  max-height: 14rem;
  overflow-y: auto;
  margin: 0;
  padding: 0.2rem;
  list-style: none;
}
.slist li {
  padding: 0.3rem 0.5rem;
  border-radius: 0.3333rem;
  font-size: 0.8667rem;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.slist li.at {
  background: var(--shover);
}
.slist li.on {
  font-weight: 600;
}
.slist li.none {
  color: var(--smuted);
  cursor: default;
}
</style>
