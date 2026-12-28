<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Question } from '../../composables/chatConversationsApi'
import { chatMediaPreviewUrl } from '../../composables/chatFilesApi'

// Under a question in a reply: the answers it offers and a box for another, or the answer it got.
const props = defineProps<{
  question: Question
  convId: string
  /** The reply is waiting for it, and nothing has been sent since. */
  canAnswer: boolean
}>()
const emit = defineEmits<{ answer: [text: string] }>()

const own = ref('')
// A picture deleted since leaves its option's words
const gone = ref(new Set<string>())
const pictureOf = (file: string | null | undefined): string | null => (file && !gone.value.has(file) ? file : null)
const picked = computed(() => props.question.options.find(o => o.label === props.question.answer))
const pickedPicture = computed(() => pictureOf(picked.value?.file))

function submit(): void {
  const text = own.value.trim()
  if (text) emit('answer', text)
}
</script>

<template>
  <div v-if="question.answer" class="answered">
    <img
      v-if="pickedPicture"
      :src="chatMediaPreviewUrl(convId, pickedPicture)"
      alt=""
      decoding="async"
      @error="gone.add(pickedPicture)"
    />
    <span>{{ picked ? 'You picked' : 'You answered' }}: {{ question.answer }}</span>
  </div>
  <div v-else class="answers" role="group" aria-label="Answers">
    <div class="options">
      <button
        v-for="(o, i) in question.options"
        :key="i"
        class="btn"
        :class="{ pictured: pictureOf(o.file) }"
        :disabled="!canAnswer"
        @click="emit('answer', o.label)"
      >
        <img
          v-if="o.file && pictureOf(o.file)"
          :src="chatMediaPreviewUrl(convId, o.file)"
          alt=""
          decoding="async"
          @error="gone.add(o.file)"
        />
        <span>{{ o.label }}</span>
      </button>
    </div>
    <form v-if="canAnswer" class="own" @submit.prevent="submit">
      <input v-model="own" type="text" placeholder="Or type your own answer" aria-label="Your own answer" />
      <button type="submit" class="btn" :disabled="!own.trim()">Answer</button>
    </form>
  </div>
</template>

<style scoped>
.answers,
.answered {
  margin: 0.5333rem 0 0.8rem;
}
.answered {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
  padding-left: 0.6667rem;
  border-left: 2px solid var(--sborder);
  color: var(--smuted);
}
.answered img {
  width: 3.2rem;
  height: 3.2rem;
}
.options {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.5333rem;
}
.options .btn {
  max-width: 100%;
  height: auto;
  white-space: normal;
  text-align: left;
}
.pictured {
  flex-direction: column;
  align-items: stretch;
  width: 14rem;
  padding: 0.4rem;
}
.pictured img {
  width: 100%;
  height: 12rem;
}
img {
  object-fit: contain;
  border-radius: var(--r-md);
}
.own {
  display: flex;
  gap: 0.5333rem;
  max-width: 32rem;
  margin-top: 0.5333rem;
}
.own input {
  flex: 1;
  min-width: 0;
}
</style>
