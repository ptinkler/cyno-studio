import type { Directive } from 'vue'

// `v-tip="'Rename'"`: the app's one tooltip, on the element itself (no wrapper), so a button keeps
// its place in its row. It opens on hover, on keyboard focus and on a touch held still (a quick tap does the button's
// own action; a held one shows the tip instead) and closes on leave, blur, Escape, click or a tap elsewhere. One shared bubble serves every element. Unlike `title`, keyboard users reach it;
// icon-only controls also need an `aria-label`, which callers add next to it. On hover it waits a moment (passing
// over a control shows nothing) and fades in; on keyboard focus it shows at once.
const MARGIN = 8
const MAX_WIDTH = 288
const NEEDS_ROOM = 64
const BUBBLE_ID = 'tip-bubble'
/** How long the pointer rests on an element before its tip shows. */
export const TIP_DELAY_MS = 500

let bubble: HTMLDivElement | null = null
let owner: HTMLElement | null = null
let pending: ReturnType<typeof setTimeout> | undefined

function ensureBubble(): HTMLDivElement {
  if (bubble?.isConnected) return bubble
  bubble = document.createElement('div')
  bubble.id = BUBBLE_ID
  bubble.className = 'tip-bubble'
  bubble.setAttribute('role', 'tooltip')
  document.body.append(bubble)
  return bubble
}

function show(el: HTMLElement, text: string): void {
  const rect = el.getBoundingClientRect()
  const pop = ensureBubble()
  pop.textContent = text
  const left = Math.max(MARGIN, Math.min(rect.left, window.innerWidth - MAX_WIDTH - MARGIN))
  pop.style.left = `${String(left)}px`
  const above = rect.top > NEEDS_ROOM
  pop.style.top = above ? 'auto' : `${String(rect.bottom + MARGIN)}px`
  pop.style.bottom = above ? `${String(window.innerHeight - rect.top + MARGIN)}px` : 'auto'
  pop.hidden = false
  el.setAttribute('aria-describedby', BUBBLE_ID)
  owner = el
}

function hide(el: HTMLElement): void {
  clearTimeout(pending)
  if (owner !== el) return
  if (bubble) bubble.hidden = true
  el.removeAttribute('aria-describedby')
  owner = null
}

const texts = new WeakMap<HTMLElement, string>()
// The text is also left as `data-tip`, so a test (or a stylesheet) can find what an element explains
function remember(el: HTMLElement, value: string | null | undefined): void {
  if (value) {
    texts.set(el, value)
    el.dataset['tip'] = value
  } else {
    texts.delete(el)
    delete el.dataset['tip']
  }
}
// Focus that a press brought (a tap or click) isn't keyboard focus: only the latter opens the tip at once
let pressed: EventTarget | null = null
const notePress = (event: Event): void => {
  pressed = event.currentTarget
  swallowClick = null // a long press that sent no click must not eat this one
}
const open = (event: Event): void => {
  const el = event.currentTarget
  if (pressed === el) return
  const text = el instanceof HTMLElement ? texts.get(el) : undefined
  if (el instanceof HTMLElement && text) show(el, text)
}
// The pointer has to rest on it first
const openSoon = (event: Event): void => {
  clearTimeout(pending)
  const el = event.currentTarget
  pending = setTimeout(() => {
    const text = el instanceof HTMLElement ? texts.get(el) : undefined
    if (el instanceof HTMLElement && text && el.isConnected) show(el, text)
  }, TIP_DELAY_MS)
}
// Touch: a finger held still for TIP_DELAY_MS shows the tip, and the click that follows the lift is swallowed (the
// press was a question, not the action). Lifting sooner, moving (a scroll) or a cancel is an ordinary tap.
const MOVE_SLOP = 10
let press: { el: HTMLElement; x: number; y: number } | null = null
let swallowClick: HTMLElement | null = null

function closeOnTapElsewhere(event: Event): void {
  if (owner && !(event.target instanceof Node && owner.contains(event.target))) hide(owner)
  if (!owner) document.removeEventListener('pointerdown', closeOnTapElsewhere, true)
}

const pressStart = (event: Event): void => {
  const el = event.currentTarget
  if (!(event instanceof PointerEvent) || event.pointerType !== 'touch' || !(el instanceof HTMLElement)) return
  clearTimeout(pending)
  press = { el, x: event.clientX, y: event.clientY }
  pending = setTimeout(() => {
    const text = texts.get(el)
    if (press?.el !== el || !text || !el.isConnected) return
    show(el, text)
    swallowClick = el
    document.addEventListener('pointerdown', closeOnTapElsewhere, true)
  }, TIP_DELAY_MS)
}
const pressMove = (event: Event): void => {
  if (!(event instanceof PointerEvent) || !press) return
  if (Math.hypot(event.clientX - press.x, event.clientY - press.y) > MOVE_SLOP) pressEnd()
}
function pressEnd(): void {
  if (owner !== press?.el) clearTimeout(pending) // lifted before the tip showed: an ordinary tap
  press = null
}
const swallow = (event: Event): void => {
  if (swallowClick !== event.currentTarget) return
  swallowClick = null
  event.preventDefault()
  event.stopImmediatePropagation()
}
// a long press would otherwise also open the browser's own menu or text selection
const noMenu = (event: Event): void => {
  if (owner === event.currentTarget || press?.el === event.currentTarget) event.preventDefault()
}

const close = (event: Event): void => {
  if (event.type === 'blur') pressed = null
  if (event.currentTarget instanceof HTMLElement) hide(event.currentTarget)
}
const closeOnEscape = (event: Event): void => {
  if (event instanceof KeyboardEvent && event.key === 'Escape') close(event)
}
const EVENTS: readonly [string, (event: Event) => void][] = [
  ['mouseenter', openSoon],
  ['focus', open],
  ['mouseleave', close],
  ['blur', close],
  ['click', close],
  ['keydown', closeOnEscape],
  ['pointerdown', notePress],
  ['pointerdown', pressStart],
  ['pointermove', pressMove],
  ['pointerup', pressEnd],
  ['pointercancel', pressEnd],
  ['contextmenu', noMenu],
]
// Capture runs before the element's own click handlers (and the close above), so a swallowed click reaches none
const CAPTURED: readonly [string, (event: Event) => void][] = [['click', swallow]]

/** The text to show; an empty or missing value shows nothing. */
export const vTip: Directive<HTMLElement, string | null | undefined> = {
  mounted(el, { value }) {
    remember(el, value)
    for (const [name, handler] of EVENTS) el.addEventListener(name, handler)
    for (const [name, handler] of CAPTURED) el.addEventListener(name, handler, true)
  },
  updated(el, { value }) {
    remember(el, value)
  },
  beforeUnmount(el) {
    hide(el)
    texts.delete(el)
    for (const [name, handler] of EVENTS) el.removeEventListener(name, handler)
    for (const [name, handler] of CAPTURED) el.removeEventListener(name, handler, true)
  },
}
