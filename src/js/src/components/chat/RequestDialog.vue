<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import BaseDialog from '../BaseDialog.vue'
import { useCopy } from '../../composables/useClipboard'

// What an image/video card sent to its provider and what came back, as
// JSON. Images in them are cut down to their type and size by the server.
const props = withDefaults(defineProps<{ request: unknown; response: unknown; error?: string | undefined }>(), {
  error: '',
})
const emit = defineEmits<{ close: [] }>()
const { copiedKey, copy } = useCopy()

const fmt = (value: unknown): string => (typeof value === 'string' ? value : JSON.stringify(value, null, 2))
const requestJson = computed(() => fmt(props.request))
const responseJson = computed(() => (props.response == null ? '' : fmt(props.response)))
const both = computed(() => JSON.stringify({ request: props.request, response: props.response }, null, 2))
</script>

<template>
  <!-- Mounted only while shown, so always open -->
  <BaseDialog open title="Request and response" width="50.6667rem" layer="modal-top" @close="emit('close')">
    <template #head>
      <button class="btn btn-sm" @click="copy(both, 'req')">
        <svg class="ic sm"><use :href="copiedKey === 'req' ? '#s-check' : '#s-copy'" /></svg
        >{{ copiedKey === 'req' ? 'Copied' : 'Copy JSON' }}
      </button>
      <RouterLink class="btn btn-sm" :to="{ name: 'studio-requests' }" @click="emit('close')">All requests</RouterLink>
    </template>
    <p v-if="error" class="req-error">{{ error }}</p>
    <template v-if="request != null">
      <h4>Sent</h4>
      <pre class="req-json">{{ requestJson }}</pre>
      <h4>Response</h4>
      <pre v-if="responseJson" class="req-json">{{ responseJson }}</pre>
      <p v-else class="req-none">
        Nothing recorded (the connection failed, or this was made before responses were logged).
      </p>
    </template>
  </BaseDialog>
</template>

<style scoped>
h4 {
  margin-top: 0.1333rem;
  font-size: 0.8rem;
  font-weight: 650;
  color: var(--sfaint);
  text-transform: uppercase;
  letter-spacing: 0.06em;
}

.req-none {
  font-size: 0.8333rem;
  color: var(--smuted);
}

.req-error {
  font-size: 0.8333rem;
  color: var(--sdanger);
}

.req-json {
  padding: 0.6667rem 0.8rem;
  border-radius: var(--r);
  background: var(--sbg2);
  font-size: 0.8rem;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
