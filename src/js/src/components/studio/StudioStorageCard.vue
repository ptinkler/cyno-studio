<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import { showToastKey, noToast } from '../../injection'
import { confirmDialog } from '../../composables/useDialog'
import { deadFileUrl, deadThumbUrl, deadZipUrl, deleteDeadFiles, scanStorage } from '../../composables/storageApi'
import type { DeadFile } from '../../composables/storageApi'
import { groupDeadFiles } from '../../utils/deadFiles'
import { bytes } from '../../utils/bytes'
import { ago } from '../../utils/ago'
import { vTip } from '../../directives/tip'
import { messageOf } from '../../utils/errors'

// Admin only: files on disk that no user's Media list can show (a chat folder nobody owns, a half-done delete, a
// library file of nobody, a file the app never looks at), to look at, download and delete
const showToast = inject(showToastKey, noToast)

const files = ref<DeadFile[] | null>(null)
const scanning = ref(false)
const deleting = ref(false)
const picked = ref<ReadonlySet<string>>(new Set())
const groups = computed(() => groupDeadFiles(files.value ?? []))
const pickedSize = computed(() =>
  (files.value ?? []).filter(f => picked.value.has(f.path)).reduce((n, f) => n + f.size, 0),
)

async function scan(): Promise<void> {
  scanning.value = true
  try {
    files.value = (await scanStorage()).files
    picked.value = new Set()
  } catch (e) {
    showToast(messageOf(e), 'error')
  } finally {
    scanning.value = false
  }
}

const allIn = (list: readonly DeadFile[]): boolean => list.every(f => picked.value.has(f.path))
function pick(list: readonly DeadFile[], on: boolean): void {
  const next = new Set(picked.value)
  for (const f of list) {
    if (on) next.add(f.path)
    else next.delete(f.path)
  }
  picked.value = next
}
const nameOf = (path: string): string => path.slice(path.lastIndexOf('/') + 1)

async function remove(): Promise<void> {
  const n = picked.value.size
  const ok = await confirmDialog({
    title: `Delete ${String(n)} file${n === 1 ? '' : 's'} (${bytes(pickedSize.value)})?`,
    message: "They go from the disk for good. This can't be undone.",
    confirmLabel: 'Delete',
    danger: true,
  })
  if (!ok) return
  deleting.value = true
  try {
    const r = await deleteDeadFiles([...picked.value])
    const left = r.skipped.length ? `; ${String(r.skipped.length)} left (no longer dead, or gone)` : ''
    showToast(`Deleted ${String(r.deleted.length)} (${bytes(r.bytes)})${left}`, r.skipped.length ? 'error' : 'success')
  } catch (e) {
    showToast(messageOf(e), 'error')
  } finally {
    deleting.value = false
  }
  await scan()
}
</script>

<template>
  <section class="scard storage">
    <div class="ctitle">Storage check</div>
    <div class="cnote">
      Files on disk that no user's Media list can show. A file changed in the last hour isn't listed.
    </div>
    <div v-if="files && !groups.length" class="cnote">Nothing found: every file belongs to someone.</div>
    <div v-for="g in groups" :key="g.key" class="sgroup">
      <div class="shead">
        <input
          type="checkbox"
          :checked="g.folders.every(f => allIn(f.files))"
          :aria-label="`Select ${g.label}`"
          @change="
            pick(
              g.folders.flatMap(f => f.files),
              ($event.target as HTMLInputElement).checked,
            )
          "
        />
        <span v-tip="g.hint" class="slabel">{{ g.label }}</span>
        <span class="smeta">{{ g.count }} · {{ bytes(g.size) }}</span>
        <a class="linkbtn" :href="deadZipUrl(g.key)" download>Download zip</a>
      </div>
      <details v-for="folder in g.folders" :key="folder.path" class="sfolder">
        <summary>
          <input
            type="checkbox"
            :checked="allIn(folder.files)"
            :aria-label="`Select ${folder.path}`"
            @click.stop
            @change="pick(folder.files, ($event.target as HTMLInputElement).checked)"
          />
          <span class="spath">{{ folder.path }}/</span>
          <span class="smeta">{{ folder.files.length }} · {{ bytes(folder.size) }}</span>
          <a class="linkbtn" :href="deadZipUrl(g.key, folder.path)" download @click.stop>Zip</a>
        </summary>
        <label v-for="f in folder.files" :key="f.path" class="sfile">
          <input
            type="checkbox"
            :checked="picked.has(f.path)"
            @change="pick([f], ($event.target as HTMLInputElement).checked)"
          />
          <img
            v-if="f.kind === 'image' || f.kind === 'video'"
            class="sthumb"
            :src="deadThumbUrl(f.path)"
            alt=""
            loading="lazy"
          />
          <span v-else class="sthumb"></span>
          <a class="sname" :href="deadFileUrl(f.path)" target="_blank" rel="noopener">{{ nameOf(f.path) }}</a>
          <span class="smeta">{{ bytes(f.size) }} · {{ ago(f.modified) }}</span>
        </label>
      </details>
    </div>
    <div class="cactions">
      <button class="btn" :disabled="scanning" @click="scan">
        {{ scanning ? 'Scanning…' : files ? 'Scan again' : 'Scan' }}
      </button>
      <button v-if="picked.size" class="btn btn-danger-quiet" :disabled="deleting" @click="remove">
        Delete {{ picked.size }} ({{ bytes(pickedSize) }})
      </button>
    </div>
  </section>
</template>

<style scoped>
.sgroup + .sgroup {
  margin-top: 0.8rem;
}
.shead,
.sfolder summary,
.sfile {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
  font-size: 0.8667rem;
}
.shead {
  padding: 0.2667rem 0;
}
.slabel {
  font-weight: 600;
}
.smeta {
  margin-left: auto;
  color: var(--smuted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.sfolder summary {
  padding: 0.2rem 0 0.2rem 1.0667rem;
  cursor: pointer;
}
.spath,
.sname {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sfile {
  padding: 0.1333rem 0 0.1333rem 2.1333rem;
}
.sthumb {
  flex: none;
  width: 2.1333rem;
  height: 2.1333rem;
  object-fit: cover;
  border-radius: var(--r-sm);
  background: var(--spanel2);
}
</style>
