<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import {
  fetchUploadPrefs,
  saveUploadPrefs,
  testSelfhost,
  UPLOAD_HOSTS,
  EXPIRY_LABELS,
} from '../../composables/useAccount'

type Settings = Awaited<ReturnType<typeof fetchUploadPrefs>>

const prefs = reactive<Settings['prefs']>({ primary: 'pollo', backup: null, expiry_minutes: 60, selfhost_base: '' })
// Fallback mirrors the backend (web/upload_settings.py) so the form behaves
// sanely before the fetch lands or if it fails — litterbox/selfhost retention
// is user-settable, so don't default "Keep for" to locked.
const meta = reactive({
  expiry_options: [60, 720, 1440, 4320],
  expiry_configurable: ['litterbox', 'selfhost'],
  public_base_url_set: false,
})
const saving = ref(false)
const message = ref('')
const testing = ref(false)
const testResult = ref<{ ok: boolean; detail: string } | null>(null)

const usesPollo = computed(() => prefs.primary === 'pollo' || prefs.backup === 'pollo')
const usesSelfhost = computed(() => prefs.primary === 'selfhost' || prefs.backup === 'selfhost')
const expiryEditable = computed(() =>
  [prefs.primary, prefs.backup].some(host => host !== null && meta.expiry_configurable.includes(host)),
)

async function load(): Promise<void> {
  try {
    const loaded = await fetchUploadPrefs()
    Object.assign(prefs, loaded.prefs)
    meta.expiry_options = loaded.expiry_options
    meta.expiry_configurable = loaded.expiry_configurable
    meta.public_base_url_set = loaded.public_base_url_set
  } catch {
    /* keep defaults */
  }
}

async function save(): Promise<void> {
  saving.value = true
  message.value = ''
  try {
    const saved = await saveUploadPrefs({ ...prefs, backup: prefs.backup === '' ? null : prefs.backup })
    Object.assign(prefs, saved.prefs)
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
    testResult.value = await testSelfhost(prefs.selfhost_base)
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
    <div class="ctitle">Pollo</div>
    <p class="cnote">
      Source uploads. Pollo only accepts a link, so an image, audio or video you attach is put somewhere it can fetch it
      from first. By default that is Pollo's own storage: nothing to set up, and no one else gets the file. A temp host
      or this instance can be used instead.
    </p>

    <div class="rows">
      <div class="urow">
        <label class="ul">Primary host</label>
        <select v-model="prefs.primary">
          <option v-for="h in UPLOAD_HOSTS" :key="h.id" :value="h.id">{{ h.label }}</option>
        </select>
      </div>

      <div class="urow">
        <label class="ul">Backup host</label>
        <select v-model="prefs.backup">
          <option :value="null">None</option>
          <option v-for="h in UPLOAD_HOSTS" :key="h.id" :value="h.id" :disabled="h.id === prefs.primary">
            {{ h.label }}
          </option>
        </select>
      </div>

      <div class="urow">
        <label class="ul">Keep for</label>
        <select v-model.number="prefs.expiry_minutes" :disabled="!expiryEditable">
          <option v-for="m in meta.expiry_options" :key="m" :value="m">{{ EXPIRY_LABELS[m] || m + ' min' }}</option>
        </select>
        <span v-if="!expiryEditable" class="hint">Fixed by the selected host</span>
      </div>

      <p v-if="usesPollo" class="subnote">
        Pollo's links are public to anyone who has one, name your Pollo account, and stay up for as long as Pollo keeps
        them (at least hours; Pollo doesn't say).
      </p>

      <div v-if="usesSelfhost" class="urow selfhost">
        <label class="ul">Self-host URL</label>
        <input
          v-model="prefs.selfhost_base"
          type="url"
          placeholder="https://your-host.example.com"
          autocomplete="off"
        />
        <button class="btn btn-sm" :disabled="testing || !prefs.selfhost_base" @click="runTest">
          {{ testing ? 'Testing…' : 'Test' }}
        </button>
      </div>
      <p v-if="usesSelfhost" class="subnote">
        The public https address this instance is reachable at — Pollo fetches source media from
        <code>&lt;url&gt;/api/public-media/…</code> via a signed, expiring link.
        <span v-if="!meta.public_base_url_set"> (No <code>PUBLIC_BASE_URL</code> set, so this must be filled in.)</span>
      </p>
      <p v-if="testResult" class="subnote" :class="{ ok: testResult.ok, bad: !testResult.ok }">
        <svg class="ic sm"><use :href="testResult.ok ? '#s-check' : '#s-warn'" /></svg> {{ testResult.detail }}
      </p>
    </div>

    <div class="cactions">
      <button class="btn btn-primary" :disabled="saving" @click="save">{{ saving ? 'Saving…' : 'Save' }}</button>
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
.hint {
  font-size: 0.8rem;
  color: var(--sfaint);
}
.subnote {
  font-size: 0.8rem;
  color: var(--smuted);
  line-height: 1.5;
  margin: 2px 0 0;
}
.subnote code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.8rem;
}
.subnote.ok {
  color: var(--ssuccess);
}
.subnote.bad {
  color: var(--sdanger);
}
</style>
