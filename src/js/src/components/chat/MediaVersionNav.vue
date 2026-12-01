<script setup lang="ts">
import { vTip } from '../../directives/tip'
import { computed, ref } from 'vue'
import type { MediaCard } from '../../composables/chatConversationsApi'
import { hiddenCount, shownIndex, stepFrom, steps } from '../../utils/mediaVersions'

// ‹ 2/3 › on a picture or video: its versions, oldest first (failed attempts too). Hidden ones are skipped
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
      title="Previous version"
      @click="prev !== null && emit('step', prev)"
    >
      ‹
    </button>
    <span v-tip="`Version ${String(position)}: ${item.prompt || ''}`">{{ position }}/{{ list.length }}</span>
    <button :disabled="!canSwitch || next === null" title="Next version" @click="next !== null && emit('step', next)">
      ›
    </button>
    <button
      v-if="hidden"
      v-tip="showHidden ? 'Skip the hidden versions again' : 'Show the hidden versions'"
      class="hidden-toggle"
      :class="{ on: showHidden }"
      @click="showHidden = !showHidden"
    >
      {{ hidden }} hidden
    </button>
    <button
      v-if="item.hidden"
      v-tip="'Stop hiding this version'"
      class="hidden-toggle"
      @click="emit('hide', { index: shownIndex(item), hidden: false })"
    >
      Unhide
    </button>
  </div>
</template>

<style scoped>
.ver-nav {
  position: absolute;
  bottom: 0.4rem;
  left: 0.4rem;
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 1px 0.2667rem;
  border-radius: 66.6rem;
  background: rgb(0 0 0 / 55%);
  color: #fff;
  font-size: 0.8rem;
  opacity: 0;
  transition: opacity 0.12s;
}
:global(.media-item:hover) .ver-nav,
.ver-nav:focus-within {
  opacity: 1;
}
.ver-nav button {
  padding: 0 0.2rem;
  border: none;
  background: none;
  color: inherit;
  font-size: 0.9rem;
  line-height: 1;
  cursor: pointer;
}
.ver-nav button:disabled {
  opacity: 0.35;
  cursor: default;
}
.ver-nav .hidden-toggle {
  font-size: 0.7rem;
  opacity: 0.8;
}
.ver-nav .hidden-toggle.on {
  text-decoration: underline;
}
</style>
