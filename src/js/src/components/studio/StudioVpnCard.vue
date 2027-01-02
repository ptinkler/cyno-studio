<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { fetchVpnStatus, restartVpn, switchVpnCountry } from '../../composables/vpnApi'
import PickMenu from '../PickMenu.vue'

type Status = Awaited<ReturnType<typeof fetchVpnStatus>>

const RECHECK_MS = 10_000
const status = ref<Status | null>(null)
const loading = ref(false)
const busy = ref<'restart' | 'switch' | ''>('')
const country = ref('')
const message = ref('')

async function load(): Promise<void> {
  loading.value = true
  try {
    status.value = await fetchVpnStatus()
    country.value = status.value.server_countries[0] ?? ''
  } catch {
    status.value = null
  } finally {
    loading.value = false
  }
}
const options = computed(() => (status.value?.choices ?? []).map(c => ({ value: c, label: c })))
const isCurrent = computed(() => country.value === (status.value?.server_countries[0] ?? ''))

async function change(kind: 'restart' | 'switch'): Promise<void> {
  busy.value = kind
  message.value = ''
  try {
    const result = await (kind === 'switch' ? switchVpnCountry(country.value) : restartVpn())
    message.value = result.message
    setTimeout(() => void load(), RECHECK_MS)
  } catch (e) {
    message.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = ''
  }
}

onMounted(load)
</script>

<template>
  <section class="scard">
    <div class="ctitle">Network / VPN</div>
    <div v-if="loading && !status" class="cnote">Checking…</div>
    <template v-else-if="status">
      <div class="row">
        <span class="k">Tunnel</span>
        <span class="v" :class="status.vpn?.status === 'running' ? 'ok' : 'bad'">{{
          status.vpn?.status || 'unknown'
        }}</span>
      </div>
      <div class="row">
        <span class="k">Public IP</span>
        <span class="v">{{ status.public_ip?.ip || '—' }}</span>
      </div>
      <div class="row">
        <span class="k">Country</span>
        <span class="v">{{ (status.server_countries || []).join(', ') || status.public_ip?.country || '—' }}</span>
      </div>
      <div class="cactions">
        <PickMenu v-model="country" label="VPN country" :options="options" :disabled="!!busy" />
        <button class="btn" :disabled="!!busy || isCurrent" @click="change('switch')">
          {{ busy === 'switch' ? 'Switching…' : 'Switch country' }}
        </button>
        <button class="btn" :disabled="!!busy" @click="change('restart')">
          {{ busy === 'restart' ? 'Restarting…' : 'Restart tunnel' }}
        </button>
        <span v-if="message" class="cmsg">{{ message }}</span>
      </div>
      <div class="cnote">A switch lasts until the VPN container restarts.</div>
    </template>
    <div v-else class="cnote">VPN control server unreachable.</div>
  </section>
</template>

<style scoped>
.cactions {
  flex-wrap: wrap;
}
.cactions > * {
  flex-shrink: 0;
}
.cactions + .cnote {
  margin: 0.6667rem 0 0;
}
.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.2667rem 0;
  font-size: 0.8667rem;
}
.k {
  color: var(--smuted);
}
.v {
  color: var(--sfg);
  font-variant-numeric: tabular-nums;
}
.v.ok {
  color: var(--ssuccess);
}
.v.bad {
  color: var(--swarn);
}
</style>
