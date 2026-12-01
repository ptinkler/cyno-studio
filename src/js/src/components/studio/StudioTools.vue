<script setup lang="ts">
import { computed, inject, onMounted, ref } from 'vue'
import PageBar from './PageBar.vue'
import { messageOf } from '../../utils/errors'
import { clearBlocked, fetchBlockedCounts } from '../../composables/mediaApi'
import { confirmDialog } from '../../composables/useDialog'
import { noToast, showToastKey } from '../../injection'
defineEmits<{ close: []; navigate: [route: string]; import: [] }>()
const showToast = inject(showToastKey, noToast)

// `path` so each row is a real link (right-click, new tab); `route` is what the
// click emits for in-app navigation. They must agree — see STUDIO_PANE_PATH.
const TOOLS: readonly { route: string; path: string; label: string; note: string; icon: string }[] = [
  {
    route: 'characters',
    path: '/characters',
    label: 'Characters',
    note: 'Reusable characters for chats and generations, and which go with every chat',
    icon: '#s-user',
  },
  {
    route: 'instructions',
    path: '/instructions',
    label: 'Instructions',
    note: 'Snippets and groups sent to the chat model, and which go with every chat',
    icon: '#s-scroll',
  },
  { route: 'presets', path: '/presets', label: 'Presets', note: 'Saved model and option sets', icon: '#s-bookmark' },
  { route: 'usage', path: '/usage', label: 'Credit usage', note: 'Balances for every provider', icon: '#s-coin' },
  {
    route: 'request-log',
    path: '/requests',
    label: 'Request log',
    note: 'What was sent to each provider',
    icon: '#s-list',
  },
]

// Generations a content filter refused (and black images saved before the app spotted them): a row to clear them,
// shown only while there are some
const blocked = ref({ moderated: 0, black: 0 })
const blockedTotal = computed(() => blocked.value.moderated + blocked.value.black)
const blockedNote = computed(() =>
  [
    blocked.value.moderated && `${String(blocked.value.moderated)} blocked by a content filter`,
    blocked.value.black && `${String(blocked.value.black)} all-black picture${blocked.value.black === 1 ? '' : 's'}`,
  ]
    .filter(Boolean)
    .join(' · '),
)
async function loadBlocked(): Promise<void> {
  try {
    blocked.value = await fetchBlockedCounts()
  } catch {
    blocked.value = { moderated: 0, black: 0 }
  }
}
async function clearAll(): Promise<void> {
  const n = blockedTotal.value
  const ok = await confirmDialog({
    title: `Clear ${String(n)} blocked generation${n === 1 ? '' : 's'}?`,
    message: `${blockedNote.value}. Their cards leave the chats and galleries, and black pictures are deleted.`,
    confirmLabel: 'Clear',
    danger: true,
  })
  if (!ok) return
  try {
    const { cleared } = await clearBlocked()
    showToast(`Cleared ${String(cleared)} blocked generation${cleared === 1 ? '' : 's'}`, 'success')
  } catch (e) {
    showToast(messageOf(e), 'error')
  }
  await loadBlocked()
}
onMounted(loadBlocked)
</script>

<template>
  <div class="page">
    <PageBar @back="$emit('close')">
      <template #title>Tools &amp; library</template>
    </PageBar>
    <div class="pwrap narrow">
      <div class="links">
        <a v-for="t in TOOLS" :key="t.route" class="link" :href="t.path" @click.prevent="$emit('navigate', t.route)">
          <span class="licon"
            ><svg class="ic"><use :href="t.icon" /></svg
          ></span>
          <span class="lmain"
            ><span class="llabel">{{ t.label }}</span
            ><span class="lnote">{{ t.note }}</span></span
          >
          <svg class="ic"><use href="#s-chev" /></svg>
        </a>
        <button class="link" @click="$emit('import')">
          <span class="licon"
            ><svg class="ic"><use href="#s-swap" /></svg
          ></span>
          <span class="lmain"
            ><span class="llabel">Import / Export</span
            ><span class="lnote">Move chats between instances, or bring in a ChatGPT export</span></span
          >
          <svg class="ic"><use href="#s-chev" /></svg>
        </button>
        <button v-if="blockedTotal" class="link" @click="clearAll">
          <span class="licon"
            ><svg class="ic"><use href="#s-trash" /></svg
          ></span>
          <span class="lmain"
            ><span class="llabel">Clear blocked generations ({{ blockedTotal }})</span
            ><span class="lnote">{{ blockedNote }}</span></span
          >
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.links {
  display: flex;
  flex-direction: column;
  gap: 2px;
  border: 1px solid var(--sborder);
  background: var(--sbg);
  border-radius: var(--r-lg);
  padding: 0.4rem;
}
.link {
  text-decoration: none;
  display: flex;
  align-items: center;
  gap: 0.8rem;
  padding: 0.6667rem 0.8rem;
  border: none;
  border-radius: var(--r);
  background: none;
  color: var(--sfg);
  cursor: pointer;
  text-align: left;
}
.link:hover {
  background: var(--shover);
}
/* Each row's icon on a soft tile */
.licon {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 2.2667rem;
  height: 2.2667rem;
  border-radius: var(--r);
  background: var(--saccent-soft);
  color: var(--saccent);
}
.lmain {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}
.llabel {
  font-size: 0.9rem;
  font-weight: 500;
}
.lnote {
  font-size: 0.8rem;
  color: var(--smuted);
}
.link > .ic {
  color: var(--sfaint);
  flex-shrink: 0;
}
</style>
