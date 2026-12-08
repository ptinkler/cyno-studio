<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { fetchUploadSettings, saveUploadSetting, testUploadSetting } from '../../composables/useAccount'

type Settings = Awaited<ReturnType<typeof fetchUploadSettings>>

const current = ref<Settings>({ kind: 'default', host: '', selfhost_base: '' })
const draft = ref('')
const saving = ref(false)
const message = ref('')
const testing = ref(false)
const testResult = ref<{ ok: boolean; detail: string } | null>(null)

const KIND_LABELS: Record<Settings['kind'], string> = {
  default: "Pollo's own upload",
  self: 'this instance (self-host)',
  form: 'upload address',
  bucket: 'bucket',
}
const now = computed(() => KIND_LABELS[current.value.kind] + (current.value.host ? ` · ${current.value.host}` : ''))

async function load(): Promise<void> {
  try {
    current.value = await fetchUploadSettings()
  } catch {
    /* keep the default view */
  }
}

async function save(target: string): Promise<void> {
  saving.value = true
  message.value = ''
  testResult.value = null
  try {
    current.value = await saveUploadSetting(target)
    draft.value = ''
    message.value = 'Saved'
  } catch (e) {
    message.value = e instanceof Error ? e.message : String(e)
  } finally {
    saving.value = false
  }
}

async function runTest(): Promise<void> {
  testing.value = true
  testResult.value = null
  try {
    testResult.value = await testUploadSetting(draft.value.trim() ? draft.value : null)
  } catch (e) {
    testResult.value = { ok: false, detail: e instanceof Error ? e.message : String(e) }
  } finally {
    testing.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="scard">
    <div class="ctitle">Media uploads</div>
    <p class="cnote">
      Pollo only takes a link, so a picture, sound or video you attach is put online for it to fetch: by default on
      Pollo's own upload. Set an upload address to send it somewhere else instead. If that fails, the job stops with the
      reason; nothing goes to Pollo's upload in its place.
    </p>

    <div class="rows">
      <div class="urow">
        <span class="ul">Now</span>
        <span class="now">{{ now }}</span>
        <button v-if="current.kind !== 'default'" class="btn btn-sm" :disabled="saving" @click="save('')">
          Use Pollo's upload
        </button>
      </div>
      <div class="urow">
        <label class="ul" for="upload-target">Upload address</label>
        <input
          id="upload-target"
          v-model="draft"
          type="password"
          autocomplete="off"
          spellcheck="false"
          placeholder="https://…, s3://…, or self"
        />
        <button class="btn btn-sm" :disabled="testing" @click="runTest">{{ testing ? 'Testing…' : 'Test' }}</button>
      </div>
      <ul class="subnote forms">
        <li>
          <code>https://host/upload#key=value</code>: a host that takes the file as the form field <code>file</code> and
          answers with a link. Options after <code>#</code> are sent as form fields and headers, e.g.
          <code>https://tmpfiles.org/api/v1/upload#expire=600</code>.
        </li>
        <li>
          <code>s3://ACCESS_KEY:SECRET_KEY@endpoint/bucket?region=auto&amp;expires=900</code>: a bucket; Pollo gets a
          link that works for <code>expires</code> seconds (60–3600).
        </li>
        <li>
          <code>self</code>: this instance serves the file from
          <code>{{ current.selfhost_base || 'PUBLIC_BASE_URL (not set)' }}</code>, which must be reachable from the
          internet.
        </li>
      </ul>
      <p class="subnote">
        Test uploads a small grey picture and checks the link serves it. The address is stored encrypted.
      </p>
      <p v-if="testResult" class="subnote" :class="{ ok: testResult.ok, bad: !testResult.ok }">
        <svg class="ic sm"><use :href="testResult.ok ? '#s-check' : '#s-warn'" /></svg> {{ testResult.detail }}
      </p>
    </div>

    <div class="cactions">
      <button class="btn btn-primary" :disabled="saving || !draft.trim()" @click="save(draft)">
        {{ saving ? 'Saving…' : 'Save' }}
      </button>
      <span v-if="message" class="cmsg">{{ message }}</span>
    </div>
  </section>
</template>

<style scoped>
.rows {
  display: flex;
  flex-direction: column;
  gap: 0.5333rem;
}
.urow {
  display: grid;
  grid-template-columns: 7.3333rem 1fr auto;
  align-items: center;
  gap: 0.6667rem;
}
.ul {
  color: var(--sfg);
  font-size: 0.9rem;
  text-transform: none;
  letter-spacing: 0;
  font-weight: 400;
}
.now {
  font-size: 0.9rem;
  color: var(--smuted);
}
.subnote {
  font-size: 0.8rem;
  color: var(--smuted);
  line-height: 1.5;
  margin: 2px 0 0;
}
.forms {
  padding-left: 1.1rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.subnote code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.8rem;
  word-break: break-all;
}
.subnote.ok {
  color: var(--ssuccess);
}
.subnote.bad {
  color: var(--sdanger);
}
</style>
