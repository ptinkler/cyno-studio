<script setup lang="ts">
import { computed, ref } from 'vue'
import { vTip } from '../../directives/tip'
import type { RequestLogEntry } from '../../composables/chatFilesApi'
import { useCopy } from '../../composables/useClipboard'
import { ALL_PROVIDERS, PROVIDER_COLOR, PROVIDER_IDS } from '../../composables/modelTags'
import type { Provider } from '../../composables/modelTags'
import { ago } from '../../utils/ago'

// One provider call in the request log: a line that opens on what was sent and what came back
const props = defineProps<{ entry: RequestLogEntry; ok: boolean; model: string }>()
const { copiedKey, copy } = useCopy()
const open = ref(false)

const provider = computed<Provider | null>(() =>
  (PROVIDER_IDS as readonly string[]).includes(props.entry.provider) ? (props.entry.provider as Provider) : null,
)
const tint = computed(() => ({ '--tint': provider.value ? PROVIDER_COLOR[provider.value] : 'var(--sborder)' }))
const providerLabel = computed(() => (provider.value ? ALL_PROVIDERS[provider.value].label : props.entry.provider))
const flagged = computed(() => Object.values(props.entry.flags ?? {}).some(v => v.toLowerCase() === 'true'))
const fullTime = computed(() =>
  new Date(props.entry.at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' }),
)
const json = (value: unknown): string => JSON.stringify(value, null, 2)
</script>

<template>
  <div class="entry" :class="{ bad: !ok, open }" :style="tint">
    <button class="row" :aria-expanded="open" @click="open = !open">
      <span v-if="ok" class="status good" aria-label="Succeeded"
        ><svg class="ic sm"><use href="#s-check" /></svg
      ></span>
      <span v-else class="status fail">{{ entry.status ?? 'Failed' }}</span>
      <span class="model">{{ model || '—' }}</span>
      <span class="provider">{{ providerLabel }}</span>
      <span class="path">{{ entry.path }}</span>
      <span v-if="flagged" v-tip="json(entry.flags)" class="flag"
        ><svg class="ic sm"><use href="#s-flag" /></svg> flagged</span
      >
      <span class="secs">{{ entry.seconds != null ? `${entry.seconds} s` : '' }}</span>
      <span v-tip="fullTime" class="when">{{ ago(entry.at) }}</span>
    </button>
    <p v-if="entry.error" class="err">{{ entry.error }}</p>
    <div v-if="open" class="detail">
      <button class="btn btn-sm" @click="copy(json(entry), entry.at)">
        <svg class="ic sm"><use :href="copiedKey === entry.at ? '#s-check' : '#s-copy'" /></svg
        >{{ copiedKey === entry.at ? 'Copied' : 'Copy JSON' }}
      </button>
      <h4>Sent</h4>
      <pre>{{ json(entry.request) }}</pre>
      <h4>Response</h4>
      <pre v-if="entry.response != null">{{
        typeof entry.response === 'string' ? entry.response : json(entry.response)
      }}</pre>
      <p v-else class="sub">Nothing recorded (the connection failed, or the provider sent no body).</p>
    </div>
  </div>
</template>

<style scoped>
/* Each call wears its provider's pastel down its left edge */
.entry {
  border: 1px solid var(--sborder);
  border-left: 3px solid var(--tint);
  border-radius: var(--r);
  overflow: hidden;
  background: var(--sbg);
}
.entry.bad {
  border-color: color-mix(in srgb, var(--sdanger) 45%, transparent);
  border-left-color: var(--tint);
}
.row {
  display: flex;
  align-items: center;
  gap: 0.6667rem;
  width: 100%;
  padding: 0.3333rem 0.6667rem;
  background: none;
  border: none;
  color: var(--sfg);
  cursor: pointer;
  text-align: left;
  font-size: 0.8333rem;
  font-variant-numeric: tabular-nums;
}
.row:hover,
.entry.open .row {
  background: var(--shover);
}
.status {
  display: inline-flex;
  justify-content: center;
  min-width: 2.2667rem;
}
.status.good {
  color: var(--sfaint);
}
.status.fail {
  color: var(--sdanger);
  font-weight: 700;
}
.model {
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 16rem;
}
.provider {
  color: var(--smuted);
  white-space: nowrap;
}
.path {
  flex: 1;
  min-width: 0;
  color: var(--sfaint);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.flag {
  color: var(--swarn);
  white-space: nowrap;
}
.secs,
.when {
  color: var(--sfaint);
  white-space: nowrap;
}
.secs {
  min-width: 3rem;
  text-align: right;
}
.when {
  min-width: 4.6667rem;
  text-align: right;
}
.err {
  padding: 0 0.6667rem 0.4rem 3.6rem;
  color: var(--sdanger);
  font-size: 0.8rem;
}
.detail {
  padding: 0.6667rem 0.8rem;
  border-top: 1px solid var(--sborder2);
}
.detail h4 {
  font-size: 0.8rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--sfaint);
  margin: 0.6667rem 0 0.2667rem;
}
.detail pre {
  background: var(--sbg2);
  border-radius: var(--r);
  padding: 0.6667rem;
  overflow-x: auto;
  font-size: 0.8rem;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
