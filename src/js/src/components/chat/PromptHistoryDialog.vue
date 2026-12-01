<script setup lang="ts">
import { computed } from 'vue'
import BaseDialog from '../BaseDialog.vue'
import { wordDiff } from '../../utils/wordDiff'

// A prompt's wordings, newest first, each marked up against the one before it (added words green, removed ones
// struck through), with the one in use marked. "Use this wording" makes it the one the next redo answers.
const props = defineProps<{ open: boolean; wordings: readonly string[]; shown: number; canSwitch: boolean }>()
const emit = defineEmits<{ close: []; pick: [index: number] }>()

const entries = computed(() =>
  props.wordings
    .map((text, index) => ({
      index,
      parts: index === 0 ? [{ text, kind: 'same' as const }] : wordDiff(props.wordings[index - 1] ?? '', text),
    }))
    .reverse(),
)
</script>

<template>
  <BaseDialog :open="open" title="Prompt history" width="44rem" @close="emit('close')">
    <p class="sub">
      Each wording is marked up against the one before it: added words in green, removed ones crossed out.
    </p>
    <ol class="wordings">
      <li v-for="e in entries" :key="e.index" :class="{ now: e.index === shown }">
        <div class="head">
          <span class="num">Wording {{ e.index + 1 }}</span>
          <span v-if="e.index === shown" class="tag">in use</span>
          <span class="spacer"></span>
          <button
            v-if="e.index !== shown"
            class="btn btn-secondary btn-sm"
            :disabled="!canSwitch"
            @click="emit('pick', e.index)"
          >
            Use this wording
          </button>
        </div>
        <p class="text">
          <span v-for="(p, i) in e.parts" :key="i" :class="p.kind">{{ p.text }}</span>
        </p>
      </li>
    </ol>
  </BaseDialog>
</template>

<style scoped>
.sub {
  margin: 0 0 0.6rem;
  color: var(--smuted);
  font-size: 0.85rem;
}
.wordings {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  max-height: 60vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}
.wordings li {
  padding: 0.6rem 0.8rem;
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  background: var(--spanel2);
}
.wordings li.now {
  border-color: var(--saccent);
}
.head {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.4rem;
}
.num {
  color: var(--smuted);
  font-size: 0.8rem;
}
.tag {
  padding: 0 0.4rem;
  border-radius: 66.6rem;
  background: var(--saccent-soft);
  color: var(--sfg);
  font-size: 0.75rem;
}
.spacer {
  flex: 1;
}
.text {
  margin: 0;
  white-space: pre-wrap;
  font-size: 0.9rem;
  line-height: 1.5;
}
.added {
  border-radius: 0.2rem;
  background: rgb(46 160 67 / 25%);
}
.removed {
  border-radius: 0.2rem;
  background: rgb(248 81 73 / 20%);
  color: var(--smuted);
  text-decoration: line-through;
}
</style>
