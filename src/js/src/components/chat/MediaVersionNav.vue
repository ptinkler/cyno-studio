<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed, ref } from 'vue'
import type { MediaCard } from '../../composables/chatConversationsApi'
import { hiddenCount, shownIndex, stepFrom, steps } from '../../utils/mediaVersions'

// ‹ 2/3 › on a picture or video (always shown; the card places it top-left): its versions, oldest first (failed attempts too). Hidden ones are skipped
// unless "n hidden" is switched on; the one showing is the real one, so stepping asks the server to swap it in.
const props = defineProps<{ item: MediaCard; canSwitch: boolean }>()
const emit = defineEmits<{ step: [index: number]; hide: [pick: { index: number; hidden: boolean }] }>()

const showHidden = ref(false)
const list = computed(() => steps(props.item, showHidden.value))
const position = computed(() => list.value.indexOf(shownIndex(props.item)) + 1)
const hidden = computed(() => hiddenCount(props.item))
const prev = computed(() => stepFrom(props.item, -1, showHidden.value))
const next = computed(() => stepFrom(props.item, 1, showHidden.value))
</script>

<template>
  <div v-if="list.length > 1 || hidden" class="ver-nav" @click.stop>
    <button
      :disabled="!canSwitch || prev === null"
      aria-label="Previous version"
      @click="prev !== null && emit('step', prev)"
    >
      <svg class="ic sm"><use href="#s-chevL" /></svg>
    </button>
    <span v-tip="`Version ${String(position)}: ${item.prompt || ''}`">{{ position }}/{{ list.length }}</span>
    <button
      :disabled="!canSwitch || next === null"
      aria-label="Next version"
      @click="next !== null && emit('step', next)"
    >
      <svg class="ic sm"><use href="#s-chev" /></svg>
    </button>
    <button
      v-if="hidden"
      v-tip="showHidden ? `Skip the ${String(hidden)} hidden again` : `Show ${String(hidden)} hidden`"
      class="hidden-toggle"
      :class="{ on: showHidden }"
      :aria-label="showHidden ? 'Skip the hidden versions' : 'Show the hidden versions'"
      :aria-pressed="showHidden"
      @click="showHidden = !showHidden"
    >
      <svg class="ic sm"><use href="#s-eye" /></svg>{{ hidden }}
    </button>
    <button
      v-if="item.hidden"
      v-tip="'Stop hiding this version'"
      class="hidden-toggle"
      aria-label="Unhide"
      @click="emit('hide', { index: shownIndex(item), hidden: false })"
    >
      <svg class="ic sm"><use href="#s-eye" /></svg>
    </button>
  </div>
</template>

<style scoped>
.ver-nav {
  display: flex;
  align-items: center;
  gap: 2px;
  height: 1.8667rem;
  padding: 0 0.2rem;
  border-radius: 66.6rem;
  background: rgb(0 0 0 / 60%);
  color: #fff;
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}
.ver-nav button {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  height: 1.6rem;
  min-width: 1.6rem;
  justify-content: center;
  padding: 0 0.2rem;
  border: none;
  border-radius: 66.6rem;
  background: none;
  color: inherit;
  font-size: 0.75rem;
  cursor: pointer;
}
.ver-nav button:hover:not(:disabled) {
  background: rgb(255 255 255 / 15%);
}
.ver-nav button:disabled {
  opacity: 0.35;
  cursor: default;
}
.ver-nav .hidden-toggle {
  opacity: 0.8;
}
.ver-nav .hidden-toggle.on {
  opacity: 1;
  background: rgb(255 255 255 / 20%);
}
</style>
