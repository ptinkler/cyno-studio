<script setup lang="ts">
import { computed } from 'vue'
import RequestDetail from './RequestDetail.vue'
import { vTip } from '../../directives/tip'
import type { RequestLogEntry } from '../../composables/chatFilesApi'
import { ALL_PROVIDERS, PROVIDER_COLOR, PROVIDER_IDS } from '../../composables/modelTags'
import type { Provider } from '../../composables/modelTags'
import { ago } from '../../utils/ago'

// One provider call in the request log: a line that opens on what was sent and what came back
const props = defineProps<{ entry: RequestLogEntry; ok: boolean; model: string; open: boolean }>()
defineEmits<{ toggle: [] }>()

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
    <button class="row" :aria-expanded="open" @click="$emit('toggle')">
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
    <RequestDetail v-if="open" :entry="entry" />
  </div>
</template>

<style scoped>
/* Each call wears its provider's pastel down its left edge */
.entry {
  border: 1px solid var(--sborder);
  border-left: 3px solid var(--tint);
  border-radius: var(--r);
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
.row:hover {
  background: var(--shover);
}
/* The open call's line stays in view under the page bar while its detail scrolls past */
.entry.open .row {
  position: sticky;
  top: 3.4667rem;
  z-index: 1;
  background: var(--sbg);
  border-radius: var(--r) var(--r) 0 0;
  box-shadow: 0 1px 0 var(--sborder2);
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
</style>
