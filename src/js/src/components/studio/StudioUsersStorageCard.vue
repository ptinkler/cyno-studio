<script setup lang="ts">
import { inject, onMounted, ref } from 'vue'
import { showToastKey, noToast } from '../../injection'
import { setDiskQuota, usersStorage } from '../../composables/storageApi'
import type { UserStorage } from '../../composables/storageApi'
import { bytes } from '../../utils/bytes'
import { messageOf } from '../../utils/errors'

// Admin only: how much disk each user's files take, and the limit on it (blank = none). Over the limit, a user's
// uploads and new generations are refused until they delete something.
const showToast = inject(showToastKey, noToast)
const users = ref<UserStorage[] | null>(null)
const MB_PER_GB = 1024

async function load(): Promise<void> {
  try {
    users.value = await usersStorage()
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
}

const gbOf = (u: UserStorage): string => (u.quota_mb === null ? '' : String(+(u.quota_mb / MB_PER_GB).toFixed(2)))

/** A typed limit in GB as MB: null for blank (no limit), undefined for anything that isn't a size above 0. */
function limitMb(value: string): number | null | undefined {
  if (value.trim() === '') return null
  const mb = Math.round(Number(value) * MB_PER_GB)
  return mb >= 1 ? mb : undefined
}

const whoOf = (u: UserStorage): string => [u.name, u.email].find(Boolean) ?? u.id

async function save(u: UserStorage, value: string): Promise<void> {
  const mb = limitMb(value)
  if (mb === undefined) {
    showToast('A limit is a size above 0 GB, or blank for none', 'error')
    return
  }
  try {
    await setDiskQuota(u.id, mb)
    u.quota_mb = mb
    showToast(mb === null ? `No limit for ${whoOf(u)}` : `${whoOf(u)}: limit ${bytes(mb * 1024 * 1024)}`, 'success')
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
}

const over = (u: UserStorage): boolean => u.quota_mb !== null && u.used_bytes > u.quota_mb * 1024 * 1024

onMounted(load)
</script>

<template>
  <section class="scard">
    <div class="ctitle">Storage use</div>
    <div class="cnote">Each user's files, and their limit in GB (blank = no limit).</div>
    <div v-for="u in users ?? []" :key="u.id" class="urow">
      <span class="uname">{{ whoOf(u) }}</span>
      <span class="uused" :class="{ over: over(u) }">{{ bytes(u.used_bytes) }}</span>
      <label class="ofield ulimit">
        <span>Limit</span>
        <input
          type="text"
          inputmode="decimal"
          placeholder="None"
          :value="gbOf(u)"
          :aria-label="`Limit for ${whoOf(u)}, in GB`"
          @change="save(u, ($event.target as HTMLInputElement).value)"
        />
      </label>
    </div>
  </section>
</template>

<style scoped>
.urow {
  display: flex;
  align-items: center;
  gap: 0.8rem;
  padding: 0.2667rem 0;
  font-size: 0.8667rem;
}
.uname {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.uused {
  color: var(--smuted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.uused.over {
  color: var(--sdanger);
}
.ulimit {
  width: 8rem;
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  background: var(--spanel2);
}
</style>
