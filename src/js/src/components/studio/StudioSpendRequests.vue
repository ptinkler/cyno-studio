<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { fetchSpendRequests } from '../../composables/useChat'
import type { SpendPart, SpendRequest } from '../../composables/chatConversationsApi'
import { fmtCost, fmtDuration, shortModel } from '../../utils/format'
import { PROVIDER_COLOR, providerOf } from '../../composables/modelTags'

// Every reply that cost something, newest first. A row's total covers all the calls and
// files that reply made; click it to see them one by one.
const props = defineProps<{ days: number }>()

const requests = ref<SpendRequest[] | null>(null)
const open = ref<number | null>(null)

async function load(): Promise<void> {
  try {
    requests.value = (await fetchSpendRequests(props.days)).requests
  } catch {
    requests.value = null
  }
}
watch(() => props.days, load, { immediate: true })

const tint = (model: string | null): Record<string, string> => ({ '--tint': PROVIDER_COLOR[providerOf(model)] })
const toggle = (id: number): void => {
  open.value = open.value === id ? null : id
}
const when = (iso: string): string =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
const PROMPT_CHARS = 90
const snippet = (text: string): string => {
  const flat = text.replace(/\s+/g, ' ').trim()
  return flat.length > PROMPT_CHARS ? `${flat.slice(0, PROMPT_CHARS)}…` : flat || '(no text)'
}
const cost = (usd: number, credits: number): string =>
  [credits ? `${String(credits)} cr` : '', fmtCost(usd)].filter(Boolean).join(' · ') || '—'
const tokens = (p: SpendPart): string => {
  if (!p.prompt_tokens && !p.completion_tokens) return ''
  const thinking = p.reasoning_tokens ? ` (${p.reasoning_tokens.toLocaleString()} thinking)` : ''
  return `${p.prompt_tokens.toLocaleString()} in · ${p.completion_tokens.toLocaleString()} out${thinking}`
}
const detail = (p: SpendPart): string =>
  [tokens(p), p.seconds ? fmtDuration(p.seconds) : '', p.tools.length ? `called ${p.tools.join(', ')}` : '']
    .filter(Boolean)
    .join(' · ')
</script>

<template>
  <p v-if="!requests" class="none">Couldn't load the requests.</p>
  <p v-else-if="!requests.length" class="none">Nothing spent in this period.</p>
  <ul v-else class="rq">
    <li
      v-for="r in requests"
      :key="r.message_id"
      class="rq-item"
      :class="{ open: open === r.message_id }"
      :style="tint(r.model)"
    >
      <button type="button" class="rq-row" :aria-expanded="open === r.message_id" @click="toggle(r.message_id)">
        <svg class="ic chev"><use href="#s-chev" /></svg>
        <span class="rq-main">
          <span class="rq-prompt">{{ snippet(r.prompt) }}</span>
          <span class="rq-sub">{{ when(r.at) }} · {{ r.title }} · {{ shortModel(r.model) }}</span>
        </span>
        <span class="rq-cost">
          <span
            v-if="r.incomplete"
            v-tip="'A call stopped before the provider reported its usage, so the real cost may be higher'"
            class="warn"
            >+?</span
          >
          {{ cost(r.total_usd, 0) }}
        </span>
      </button>
      <div v-if="open === r.message_id" class="rq-parts">
        <table>
          <tbody>
            <tr v-for="(p, i) in r.parts" :key="i" :class="{ unknown: !p.complete }" :style="tint(p.model ?? r.model)">
              <td class="pl">
                {{ p.label }}<span v-if="p.model" class="pm"> · {{ shortModel(p.model) }}</span>
              </td>
              <td class="pd">{{ detail(p) }}</td>
              <td class="pc">
                <template v-if="p.complete">{{ cost(p.usd, p.credits) }}</template>
                <template v-else>unknown</template>
              </td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <td colspan="2">
                <RouterLink :to="`/${r.conversation_id}`" class="rq-link">Open chat</RouterLink>
              </td>
              <td class="pc">{{ cost(r.total_usd, 0) }}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.none {
  color: var(--smuted);
  font-size: 0.8667rem;
}
.rq {
  list-style: none;
  margin: 0;
  padding: 0;
  font-size: 0.8667rem;
}
/* Each request wears its provider's pastel, as the cards on this page do */
.rq-item {
  border-bottom: 1px solid var(--sborder2);
  background: color-mix(in srgb, var(--tint) 7%, transparent);
}
.rq-row {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
  width: 100%;
  padding: 0.4667rem 0.5333rem;
  background: none;
  border: 0;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.rq-row:hover {
  background: color-mix(in srgb, var(--tint) 10%, transparent);
}
.chev {
  flex: none;
  transition: transform 0.12s;
}
.open .chev {
  transform: rotate(90deg);
}
.rq-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.rq-prompt {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rq-sub {
  color: var(--sfaint);
  font-size: 0.8rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rq-cost {
  flex: none;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}
.warn {
  color: var(--sstar);
  font-weight: 700;
}
.rq-parts {
  padding: 0 0.5333rem 0.5333rem 1.6rem;
}
.rq-parts table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
}
.rq-parts td {
  padding: 0.2667rem 0.4rem;
  vertical-align: top;
}
.rq-parts tbody tr {
  background: color-mix(in srgb, var(--tint) 9%, transparent);
}
.pm,
.pd {
  color: var(--smuted);
}
.pc {
  text-align: right;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
tr.unknown .pc {
  color: var(--sstar);
}
tfoot td {
  border-top: 1px solid var(--sborder2);
  font-weight: 650;
}
.rq-link {
  font-weight: 400;
  color: var(--smuted);
}
</style>
