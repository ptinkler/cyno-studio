<script setup lang="ts" generic="T extends string | number | boolean">
import { computed, nextTick, onBeforeUnmount, ref, useId, useTemplateRef } from 'vue'
import type { CSSProperties } from 'vue'
import type { PickOption } from '../utils/pickOptions'

// The app's one dropdown, in place of the browser's <select>: arrows, Home/End, typing and Enter work as they do
// there. The list goes on <body>, so no scrolling panel or dialog cuts it off. `bare`: no box of its own (it sits in
// a row or pill that has one). For a list long enough to search, see studio/SearchPick.vue.
const props = defineProps<{
  options: readonly PickOption<T>[]
  /** What is being picked, for screen readers. */
  label: string
  disabled?: boolean | undefined
  bare?: boolean | undefined
}>()
const value = defineModel<T>({ required: true })

const GAP = 4
const EDGE = 8
const ROOMY = 260 // px below the button that are enough not to open upwards
const TYPING_MS = 600

const button = useTemplateRef<HTMLButtonElement>('button')
const list = useTemplateRef<HTMLUListElement>('list')
const id = useId()
const open = ref(false)
const at = ref(0)
const place = ref<CSSProperties>({})
const chosen = computed(() => props.options.findIndex(o => o.value === value.value))
// A value that isn't on offer still shows, rather than an empty box
const text = computed(() => props.options[chosen.value]?.label ?? String(value.value))

function position(el: HTMLElement): CSSProperties {
  const box = el.getBoundingClientRect()
  const below = window.innerHeight - box.bottom - GAP - EDGE
  const above = box.top - GAP - EDGE
  const up = below < ROOMY && above > below
  const right = box.left + box.right > window.innerWidth
  return {
    minWidth: `${String(box.width)}px`,
    maxHeight: `min(18rem, ${String(up ? above : below)}px)`,
    ...(up ? { bottom: `${String(window.innerHeight - box.top + GAP)}px` } : { top: `${String(box.bottom + GAP)}px` }),
    ...(right ? { right: `${String(window.innerWidth - box.right)}px` } : { left: `${String(box.left)}px` }),
  }
}

function moveTo(i: number): void {
  at.value = Math.min(Math.max(i, 0), props.options.length - 1)
  void nextTick(() => list.value?.children[at.value]?.scrollIntoView({ block: 'nearest' }))
}
function show(): void {
  if (!button.value) return
  button.value.focus({ preventScroll: true }) // Safari doesn't focus a clicked button; leaving it closes the list
  place.value = position(button.value)
  open.value = true
  moveTo(chosen.value)
  window.addEventListener('scroll', onScroll, true)
  window.addEventListener('resize', close)
}
function close(): void {
  open.value = false
  window.removeEventListener('scroll', onScroll, true)
  window.removeEventListener('resize', close)
}
// The page moved under the list (its own scrolling is fine)
function onScroll(event: Event): void {
  if (event.target !== list.value) close()
}
function pick(option: PickOption<T> | undefined): void {
  if (option) value.value = option.value
  close()
}

let typed = ''
let typedAt = 0
function find(key: string): void {
  const now = Date.now()
  typed = now - typedAt > TYPING_MS ? key : typed + key
  typedAt = now
  const i = props.options.findIndex(o => o.label.toLowerCase().startsWith(typed.toLowerCase()))
  if (i !== -1) moveTo(i)
}

const KEYS: Readonly<Record<string, () => void>> = {
  ArrowDown: () => {
    moveTo(at.value + 1)
  },
  ArrowUp: () => {
    moveTo(at.value - 1)
  },
  Home: () => {
    moveTo(0)
  },
  End: () => {
    moveTo(props.options.length - 1)
  },
  Enter: () => {
    pick(props.options[at.value])
  },
  ' ': () => {
    pick(props.options[at.value])
  },
  Escape: close,
}
const isLetter = (event: KeyboardEvent): boolean =>
  event.key.length === 1 && event.key !== ' ' && !event.ctrlKey && !event.metaKey && !event.altKey

function typeTo(key: string): void {
  if (!open.value) show()
  find(key)
}
// Enter and Space on the closed button are left to click it
const OPENERS: Readonly<Record<string, () => void>> = { ArrowDown: show, ArrowUp: show }

function onKey(event: KeyboardEvent): void {
  const run = (open.value ? KEYS : OPENERS)[event.key]
  if (!run && !isLetter(event)) return
  event.preventDefault()
  event.stopPropagation()
  if (run) run()
  else typeTo(event.key)
}
onBeforeUnmount(close)
</script>

<template>
  <button
    ref="button"
    type="button"
    class="pickmenu"
    :class="{ bare, open }"
    role="combobox"
    aria-haspopup="listbox"
    :aria-label="label"
    :aria-expanded="open"
    :aria-controls="open ? id : undefined"
    :aria-activedescendant="open ? `${id}-${at}` : undefined"
    :disabled="disabled"
    @click="open ? close() : show()"
    @keydown="onKey"
    @blur="close"
  >
    <span class="ptext" :class="{ unset: value === '' }">{{ text }}</span>
    <svg class="ic pchev" aria-hidden="true"><use href="#s-down" /></svg>
  </button>
  <Teleport to="body">
    <ul v-if="open" :id="id" ref="list" class="pop plist" role="listbox" :style="place" @mousedown.prevent.stop>
      <li
        v-for="(o, i) in options"
        :id="`${id}-${i}`"
        :key="String(o.value)"
        role="option"
        :aria-selected="i === chosen"
        :class="{ at: i === at, on: i === chosen }"
        @click="pick(o)"
        @mousemove="at = i"
      >
        <span class="otext">{{ o.label }}</span>
        <svg v-if="i === chosen" class="ic sm" aria-hidden="true"><use href="#s-check" /></svg>
      </li>
    </ul>
  </Teleport>
</template>

<style scoped>
.pickmenu {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.4rem;
  min-width: 0;
  padding: 0.4667rem 0.6667rem;
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  background: var(--spanel2);
  color: var(--sfg);
  font-size: 0.8667rem;
  line-height: 1.3;
  text-align: left;
  transition: border-color 0.12s;
}
.pickmenu:hover:not(:disabled) {
  border-color: var(--sfaint);
}
.pickmenu:focus-visible,
.pickmenu.open {
  outline: none;
  border-color: var(--saccent);
}
.pickmenu:disabled {
  opacity: 0.5;
  cursor: default;
}
.pickmenu.bare {
  padding: 0;
  border: none;
  background: none;
  font-size: inherit;
}
.ptext {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.bare .ptext.unset {
  color: var(--smuted);
}
.pchev {
  flex: none;
  width: 0.9rem;
  height: 0.9rem;
  color: var(--smuted);
  transition: transform 0.12s;
}
.open .pchev {
  transform: rotate(180deg);
}
.plist {
  position: fixed;
  z-index: var(--z-pick);
  max-width: min(22rem, calc(100vw - 1rem));
  overflow-y: auto;
  margin: 0;
  padding: 0.2667rem;
  list-style: none;
}
.plist li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1.2rem;
  padding: 0.3667rem 0.5333rem;
  border-radius: var(--r-sm);
  font-size: 0.8667rem;
  cursor: pointer;
}
.plist li.at {
  background: var(--shover);
}
.plist li.on {
  font-weight: 600;
}
.otext {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.plist .ic {
  flex: none;
  color: var(--saccent);
}
@media (pointer: coarse) {
  .plist li {
    min-height: 2.6667rem;
  }
}
</style>
