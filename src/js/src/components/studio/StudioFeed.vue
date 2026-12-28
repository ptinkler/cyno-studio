<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import { vTip } from '../../directives/tip'
import type { GenerationItem, ImagePick, RegenerateRequest, UiMessage } from '../../composables/studioTypes'
import ChatMessage from '../chat/ChatMessage.vue'

const props = withDefaults(
  defineProps<{
    messages?: readonly UiMessage[] | undefined
    active?: string | null | undefined
    sending?: boolean | undefined
  }>(),
  { messages: () => [], active: null, sending: false },
)
defineEmits<{
  retry: [message: UiMessage]
  edit: [message: UiMessage, text: string]
  resend: [message: UiMessage]
  answer: [message: UiMessage, text: string]
  branch: [id: number]
  'use-image': [pick: ImagePick]
  reword: [message: UiMessage, instruction: string]
  'text-version': [message: UiMessage, index: number]
  'show-media': [message: UiMessage]
  'media-version': [message: UiMessage, pick: { mediaId: string; index: number }]
  'media-hide': [message: UiMessage, pick: { mediaId: string; index: number; hidden: boolean; then: number | null }]
  regenerate: [message: UiMessage, request: RegenerateRequest]
  delete: [message: UiMessage]
  fork: [message: UiMessage]
  'open-chat': [id: string]
  stop: []
  'open-media': [item: GenerationItem]
}>()

// Prompts that have a response (the others can be sent again as they are), and each response's prompt
const answered = computed(() => new Set(props.messages.map(m => m.parent_id)))
const byId = computed(() => new Map(props.messages.map(m => [m.id, m])))
const promptOf = (m: UiMessage): UiMessage | null =>
  m.role === 'assistant' && m.parent_id != null ? (byId.value.get(m.parent_id) ?? null) : null

// A question can be answered while nothing follows it
const lastId = computed(() => props.messages.findLast(m => !m.lane)?.id)

const AT_BOTTOM_PX = 24 // this close to the end counts as following the latest
const FAR_PX = 600 // how far from an end before its jump button shows
const scroller = ref<HTMLElement | null>(null)
const awayFromLatest = ref(false)
const awayFromStart = ref(false)
// Whether the view sticks to the end as words stream in: scrolling up even a little lets go, back to the end holds again
let following = true
function onScroll(): void {
  const el = scroller.value
  if (!el) return
  following = el.scrollHeight - el.scrollTop - el.clientHeight < AT_BOTTOM_PX
  awayFromLatest.value = el.scrollHeight - el.scrollTop - el.clientHeight > FAR_PX
  awayFromStart.value = el.scrollTop > FAR_PX
}
function jump(to: 'start' | 'latest'): void {
  const el = scroller.value
  el?.scrollTo({ top: to === 'start' ? 0 : el.scrollHeight, behavior: 'smooth' })
}
function scrollToBottom(force = false): void {
  void nextTick(() => {
    const el = scroller.value
    if (!el) return
    if (force || following) el.scrollTop = el.scrollHeight
    onScroll()
  })
}
// Follow new messages, and streaming text on the last one
watch(
  () => props.messages.length,
  () => {
    scrollToBottom(true)
  },
)
watch(
  () => props.messages.at(-1)?.content,
  () => {
    scrollToBottom()
  },
)
watch(
  () => props.active,
  () => {
    scrollToBottom(true)
  },
)
</script>

<template>
  <div class="feedwrap">
    <div ref="scroller" class="feed" @scroll.passive="onScroll">
      <div v-if="!props.messages.length" class="empty">
        {{ active ? 'No messages yet.' : 'Start a new thread — type below.' }}
      </div>
      <div v-else class="finner">
        <ChatMessage
          v-for="m in messages"
          :key="m.id"
          :message="m"
          :conv-id="active || ''"
          :can-retry="m.role === 'assistant' && typeof m.id === 'number' && !sending && m.status !== 'streaming'"
          :can-edit="m.role === 'user' && typeof m.id === 'number' && !sending"
          :can-switch="!sending"
          :can-branch="typeof m.id === 'number' && !sending && m.status !== 'streaming'"
          :can-reword="m.role === 'assistant' && typeof m.id === 'number' && !sending && m.status !== 'streaming'"
          :can-resend="m.role === 'user' && typeof m.id === 'number' && !answered.has(m.id)"
          :can-answer="!sending && m.id === lastId"
          :prompt="promptOf(m)"
          @retry="$emit('retry', m)"
          @edit="content => $emit('edit', m, content)"
          @resend="$emit('resend', m)"
          @answer="text => $emit('answer', m, text)"
          @branch="$emit('branch', $event)"
          @use-image="$emit('use-image', $event)"
          @reword="instruction => $emit('reword', m, instruction)"
          @text-version="index => $emit('text-version', m, index)"
          @show-media="$emit('show-media', m)"
          @media-version="payload => $emit('media-version', m, payload)"
          @media-hide="payload => $emit('media-hide', m, payload)"
          @regenerate="payload => $emit('regenerate', m, payload)"
          @delete="$emit('delete', m)"
          @fork="$emit('fork', m)"
          @open-chat="$emit('open-chat', $event)"
          @stop="$emit('stop')"
          @open-media="$emit('open-media', $event)"
        />
      </div>
    </div>
    <button
      v-if="awayFromStart"
      v-tip="'Jump to the start of the thread'"
      class="jump up"
      aria-label="Jump to start"
      @click="jump('start')"
    >
      <svg class="ic"><use href="#s-up" /></svg>
    </button>
    <button v-if="awayFromLatest" class="jump latest" aria-label="Scroll to latest" @click="jump('latest')">
      <svg class="ic"><use href="#s-down" /></svg>Latest
    </button>
  </div>
</template>

<style scoped>
.feedwrap {
  flex: 1;
  min-height: 0;
  position: relative;
  display: flex;
}
.feed {
  flex: 1;
  overflow-y: auto;
  padding: 1.2rem 1.4667rem;
}
.finner {
  max-width: var(--measure);
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 0.2667rem;
}
.jump {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 0.3rem;
  border: 1px solid var(--sborder);
  background: var(--spanel2);
  color: var(--smuted);
  cursor: pointer;
  box-shadow: var(--shadow-pop);
}
.jump:hover {
  color: var(--sfg);
  border-color: var(--saccent);
}
.jump .ic {
  width: 1.1rem;
  height: 1.1rem;
}
.jump.latest {
  right: 1.6rem;
  bottom: 0.8rem;
  padding: 0.35rem 0.8rem 0.35rem 0.5rem;
  border-radius: 999px;
  font-size: 0.85rem;
}
.jump.up {
  right: 1.6rem;
  top: 0.8rem;
  padding: 0.25rem;
  border-radius: 50%;
  opacity: 0.7;
}
.jump.up:hover {
  opacity: 1;
}
</style>
