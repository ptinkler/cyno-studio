<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import HitText from './HitText.vue'
import RequestParts from './RequestParts.vue'
import type { RequestLogEntry } from '../../composables/chatFilesApi'
import { useCopy } from '../../composables/useClipboard'
import { requestView } from '../../utils/requestView'

// What one logged call sent and got back: readable (a chat's messages one by one) or as raw JSON, with a search
// that marks every match and steps through them
const props = defineProps<{ entry: RequestLogEntry }>()
const { copiedKey, copy } = useCopy()

const tab = ref<'readable' | 'raw'>('readable')
const query = ref('')
const root = ref<HTMLElement | null>(null)
const hits = ref(0)
const current = ref(0)

const view = computed(() => requestView(props.entry.request, props.entry.response))
const raw = computed(() => JSON.stringify(props.entry, null, 2))
const ROLES: Readonly<Record<string, string>> = { system: 'System', user: 'User', assistant: 'Assistant', tool: 'Tool' }
const roleLabel = (role: string): string => ROLES[role] ?? role

function marks(): HTMLElement[] {
  return [...(root.value?.querySelectorAll<HTMLElement>('mark.hit') ?? [])]
}
function focusHit(): void {
  const all = marks()
  all.forEach((m, i) => m.classList.toggle('cur', i === current.value))
  all[current.value]?.scrollIntoView({ block: 'center' })
}
function step(by: number): void {
  if (!hits.value) return
  current.value = (current.value + by + hits.value) % hits.value
  focusHit()
}
watch([query, tab], async () => {
  await nextTick()
  hits.value = marks().length
  current.value = 0
  focusHit()
})
</script>

<template>
  <div ref="root" class="detail">
    <div class="dbar">
      <span class="seg" role="group" aria-label="View">
        <button :class="{ on: tab === 'readable' }" :aria-pressed="tab === 'readable'" @click="tab = 'readable'">
          Readable
        </button>
        <button :class="{ on: tab === 'raw' }" :aria-pressed="tab === 'raw'" @click="tab = 'raw'">Raw JSON</button>
      </span>
      <span class="sbox find">
        <svg class="ic sm"><use href="#s-search" /></svg>
        <input
          v-model="query"
          type="search"
          placeholder="Find in this request"
          aria-label="Find in this request"
          @keydown.enter.prevent="step($event.shiftKey ? -1 : 1)"
        />
      </span>
      <span v-if="query.trim()" class="count">{{ hits ? `${current + 1}/${hits}` : 'none' }}</span>
      <button class="iconbtn" aria-label="Previous match" :disabled="!hits" @click="step(-1)">
        <svg class="ic sm"><use href="#s-up" /></svg>
      </button>
      <button class="iconbtn" aria-label="Next match" :disabled="!hits" @click="step(1)">
        <svg class="ic sm"><use href="#s-down" /></svg>
      </button>
      <span class="spacer"></span>
      <button class="btn btn-sm" @click="copy(raw, entry.at)">
        <svg class="ic sm"><use :href="copiedKey === entry.at ? '#s-check' : '#s-copy'" /></svg
        >{{ copiedKey === entry.at ? 'Copied' : 'Copy JSON' }}
      </button>
    </div>

    <pre v-if="tab === 'raw'" class="raw"><HitText :text="raw" :query="query" /></pre>
    <template v-else>
      <h4>Sent</h4>
      <div v-for="(m, i) in view.messages" :key="i" class="msg" :class="m.role">
        <span class="role">{{ roleLabel(m.role) }}</span>
        <RequestParts :parts="m.parts" :query="query" />
      </div>
      <div v-if="view.settings.length" class="msg settings">
        <span class="role">{{ view.messages.length ? 'Settings' : 'Request' }}</span>
        <RequestParts :parts="[{ kind: 'fields', fields: view.settings }]" :query="query" />
      </div>
      <h4>Response</h4>
      <div v-if="view.response.length || view.stats.length" class="msg">
        <span class="role">Reply</span>
        <div>
          <RequestParts :parts="view.response" :query="query" />
          <p v-if="view.stats.length" class="stats">{{ view.stats.join(' · ') }}</p>
        </div>
      </div>
      <p v-else class="empty small">Nothing recorded (the connection failed, or the provider sent no body).</p>
    </template>
  </div>
</template>

<style scoped>
.detail {
  padding: 0.6667rem 0.8rem 0.8rem;
  border-top: 1px solid var(--sborder2);
  font-size: 0.8333rem;
}
.dbar {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  margin-bottom: 0.4rem;
}
.find {
  width: 16rem;
}
/* As tall as the buttons beside it */
.find input {
  height: 2rem;
  padding-top: 0;
  padding-bottom: 0;
}
.count {
  color: var(--sfaint);
  font-size: 0.8rem;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.spacer {
  flex: 1;
}
h4 {
  font-size: 0.8rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--sfaint);
  margin: 0.8rem 0 0.4rem;
}
.msg {
  display: grid;
  grid-template-columns: 5.3333rem 1fr;
  gap: 0.6667rem;
  padding: 0.4rem 0;
  border-top: 1px solid var(--sborder2);
}
.role {
  font-size: 0.7333rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--sfaint);
  padding-top: 0.1333rem;
}
.msg.user .role {
  color: var(--saccent);
}
.msg.assistant .role {
  color: var(--ssuccess);
}
.stats {
  margin-top: 0.4rem;
  color: var(--sfaint);
}
.raw {
  background: var(--sbg2);
  border-radius: var(--r);
  padding: 0.6667rem;
  overflow-x: auto;
  font-size: 0.8rem;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
}
.detail :deep(mark.hit) {
  background: color-mix(in srgb, var(--swarn) 35%, transparent);
  color: inherit;
  border-radius: 2px;
}
.detail :deep(mark.hit.cur) {
  background: var(--swarn);
  color: var(--sbg);
}
</style>
