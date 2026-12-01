<script setup lang="ts">
import PageBar from './PageBar.vue'
import FilterPopover from './FilterPopover.vue'
import FilterRow from './FilterRow.vue'
import RequestLogRow from './RequestLogRow.vue'
import { vTip } from '../../directives/tip'
import { ref, computed, onMounted, inject } from 'vue'
import { showToastKey, noToast } from '../../injection'
import { fetchRequestLog } from '../../composables/chatFilesApi'
import type { RequestLogEntry } from '../../composables/chatFilesApi'
import { useModelName } from '../../composables/useModelName'
import { ALL_PROVIDERS, PROVIDER_IDS } from '../../composables/modelTags'
import { messageOf } from '../../utils/errors'

const emit = defineEmits<{ close: [] }>()

const LOG_SIZE = 200
const HTTP_ERROR = 400
const showToast = inject(showToastKey, noToast)
const modelName = useModelName()

const entries = ref<RequestLogEntry[]>([])
const loading = ref(true)
const failedOnly = ref(false)
const provider = ref('')
const model = ref('')
const openKey = ref<string | null>(null) // the one call opened (opening another closes it)

const ok = (entry: RequestLogEntry): boolean => !entry.error && (entry.status ?? 0) < HTTP_ERROR
// The log has the provider's own model id; the catalogue knows Pollo and Venice models by "<provider>/<id>"
const nameOf = (entry: RequestLogEntry): string =>
  entry.model ? modelName(entry.provider === 'openrouter' ? entry.model : `${entry.provider}/${entry.model}`) : ''

const keyOf = (entry: RequestLogEntry, index: number): string => `${entry.at}-${String(index)}`

const providers = computed(() => PROVIDER_IDS.filter(p => entries.value.some(e => e.provider === p)))
const models = computed(() => [...new Set(entries.value.map(nameOf).filter(Boolean))].sort())
const shown = computed(() =>
  entries.value.filter(
    e =>
      (!failedOnly.value || !ok(e)) &&
      (!provider.value || e.provider === provider.value) &&
      (!model.value || nameOf(e) === model.value),
  ),
)
const active = computed(() => (failedOnly.value ? 1 : 0) + (provider.value ? 1 : 0) + (model.value ? 1 : 0))
function clear(): void {
  failedOnly.value = false
  provider.value = ''
  model.value = ''
}

async function load(): Promise<void> {
  loading.value = true
  try {
    entries.value = (await fetchRequestLog(LOG_SIZE)).entries
  } catch (e) {
    showToast(`Couldn't load the request log: ${messageOf(e)}`, 'error')
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<template>
  <div class="page">
    <PageBar @back="emit('close')">
      <template #title>Request log</template>
      <button v-tip="'Refresh'" class="iconbtn boxed" aria-label="Refresh" @click="load">
        <svg class="ic"><use href="#s-refresh" /></svg>
      </button>
      <FilterPopover :active="active" @clear="clear">
        <FilterRow label="Show">
          <span class="seg" role="group" aria-label="Show">
            <button :class="{ on: !failedOnly }" :aria-pressed="!failedOnly" @click.prevent="failedOnly = false">
              All
            </button>
            <button :class="{ on: failedOnly }" :aria-pressed="failedOnly" @click.prevent="failedOnly = true">
              Failures
            </button>
          </span>
        </FilterRow>
        <FilterRow v-if="providers.length > 1" label="Provider">
          <select v-model="provider">
            <option value="">Any</option>
            <option v-for="p in providers" :key="p" :value="p">{{ ALL_PROVIDERS[p].label }}</option>
          </select>
        </FilterRow>
        <FilterRow v-if="models.length > 1" label="Model">
          <select v-model="model">
            <option value="">Any</option>
            <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
          </select>
        </FilterRow>
      </FilterPopover>
    </PageBar>
    <div class="pwrap wide">
      <p v-if="loading" class="empty">Loading…</p>
      <p v-else-if="!shown.length" class="empty">
        {{ entries.length ? 'Nothing matches the filters.' : 'No requests yet — send something in a chat.' }}
      </p>
      <div v-else class="list">
        <RequestLogRow
          v-for="(e, i) in shown"
          :key="keyOf(e, i)"
          :entry="e"
          :ok="ok(e)"
          :model="nameOf(e)"
          :open="openKey === keyOf(e, i)"
          @toggle="openKey = openKey === keyOf(e, i) ? null : keyOf(e, i)"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.list {
  display: flex;
  flex-direction: column;
  gap: 0.2667rem;
}
</style>
