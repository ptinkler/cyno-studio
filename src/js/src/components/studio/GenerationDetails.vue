<script setup lang="ts">
import { computed } from 'vue'
import { vTip } from '../../directives/tip'
import type { GenerationItem } from '../../composables/studioTypes'
import { useCopy } from '../../composables/useClipboard'
import { useModelName } from '../../composables/useModelName'
import { ALL_PROVIDERS, PROVIDER_COLOR, providerOf } from '../../composables/modelTags'
import { cardParams, cardSpecs, refUrl } from '../../utils/cardSpecs'
import { ratioLabel } from '../../utils/ratio'
import { ago } from '../../utils/ago'
import { asRecord } from '../../utils/storage'

// The viewer's side panel: the prompt (with Copy), a line of facts, the settings it was made with, the pictures it
// was made from, and every chat it's in. Each part only when there's something to say.
const props = defineProps<{
  item: GenerationItem
  /** What it cost, as the viewer shows it (dollars, or Pollo credits). */
  cost: string
  /** The picture's or video's own size, once it has loaded. */
  size: { width: number; height: number } | null
}>()
const emit = defineEmits<{ 'open-thread': [id: string] }>()
const { copiedKey, copy } = useCopy()
const modelName = useModelName()

const prompt = computed(() => (props.item.original_prompt ?? '') || (props.item.prompt ?? ''))
const reworded = computed(
  () => !!props.item.original_prompt && !!props.item.prompt && props.item.prompt !== props.item.original_prompt,
)
const provider = computed(() => (props.item.model ? providerOf(props.item.model) : null))
const when = computed(() => props.item.created_at ?? '')
const fullWhen = computed(() => (when.value ? new Date(when.value).toLocaleString() : ''))

/** "1344 × 768 · 16:9 landscape" */
const sizeLine = computed(() => {
  const s = props.size
  if (!s?.width || !s.height) return ''
  const ratio = s.width / s.height
  const shape = ratio > 1.05 ? 'landscape' : ratio < 0.95 ? 'portrait' : 'square'
  return `${String(s.width)} × ${String(s.height)} · ${ratioLabel(s.width, s.height)} ${shape}`
})
const params = computed(() => cardParams(props.item.params))
const specs = computed(() => cardSpecs(props.item.kind, params.value))
// The pictures it was made from (frames, references, named images, a character's), each once
const refItemFiles = (raw: unknown): string[] =>
  Array.isArray(raw)
    ? raw.flatMap((r: unknown) => {
        const file = asRecord(r)['file']
        return typeof file === 'string' ? [file] : []
      })
    : []
const sources = computed(() => {
  const p = params.value
  const files = [p.first_frame, p.last_frame, ...p.refs, ...refItemFiles(props.item.params?.['ref_items'])]
  return [...new Set(files.filter(Boolean))].map(f => ({ file: f, url: refUrl(props.item.conversation_id, f) }))
})
const chats = computed(() => {
  const listed = props.item.chats ?? []
  if (listed.length) return listed
  const id = props.item.conversation_id
  return id ? [{ id, title: props.item.conversation_title ?? null }] : []
})
</script>

<template>
  <div class="gd">
    <div class="gd-prompt">
      <p>{{ prompt || 'No prompt' }}</p>
      <button v-if="prompt" class="btn btn-sm gd-copy" @click="copy(prompt, 'prompt')">
        <svg class="ic sm"><use :href="copiedKey === 'prompt' ? '#s-check' : '#s-copy'" /></svg
        >{{ copiedKey === 'prompt' ? 'Copied' : 'Copy' }}
      </button>
    </div>
    <details v-if="reworded" class="gd-sent">
      <summary>Prompt sent to the model</summary>
      <p>{{ item.prompt }}</p>
    </details>

    <p class="gd-facts">
      <template v-if="item.model"
        ><span class="gd-model">{{ modelName(item.model) }}</span>
        <span v-if="provider" class="gd-prov" :style="{ '--tint': PROVIDER_COLOR[provider] }">{{
          ALL_PROVIDERS[provider].label
        }}</span></template
      >
      <span v-if="cost">{{ cost }}</span>
      <span v-if="when" v-tip="fullWhen">{{ ago(when) }}</span>
    </p>
    <p v-if="sizeLine" class="gd-facts">{{ sizeLine }}</p>

    <section v-if="specs.length">
      <h4>Made with</h4>
      <p class="gd-specs">{{ specs.join(' · ') }}</p>
    </section>

    <section v-if="sources.length">
      <h4>From {{ sources.length === 1 ? 'this picture' : 'these pictures' }}</h4>
      <div class="gd-thumbs">
        <img v-for="s in sources" :key="s.file" :src="s.url" alt="" loading="lazy" />
      </div>
    </section>

    <section v-if="chats.length">
      <h4>In</h4>
      <div class="gd-chats">
        <a v-for="c in chats" :key="c.id" class="gd-chat" :href="`/${c.id}`" @click.prevent="emit('open-thread', c.id)"
          >{{ c.title || 'Untitled chat' }} <svg class="ic sm"><use href="#s-chev" /></svg
        ></a>
      </div>
    </section>
  </div>
</template>

<style scoped>
.gd {
  display: flex;
  flex-direction: column;
  gap: 0.6667rem;
  font-size: 0.8667rem;
}
.gd-prompt {
  display: flex;
  align-items: flex-start;
  gap: 0.5333rem;
}
.gd-prompt p {
  flex: 1;
  color: var(--sfg);
  font-size: 0.9333rem;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
}
.gd-copy {
  flex-shrink: 0;
}
.gd-sent summary {
  cursor: pointer;
  color: var(--smuted);
  font-size: 0.8rem;
}
.gd-sent p {
  margin-top: 0.4rem;
  color: var(--smuted);
  white-space: pre-wrap;
}
.gd-facts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.2rem 0.6667rem;
  color: var(--smuted);
}
.gd-model {
  color: var(--sfg);
  font-weight: 600;
}
.gd-prov {
  padding: 0 0.4rem;
  border-radius: 66.6rem;
  background: color-mix(in srgb, var(--tint) 22%, transparent);
  color: var(--sfg);
  font-size: 0.7333rem;
}
h4 {
  margin-bottom: 0.2667rem;
  font-size: 0.7333rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--sfaint);
}
.gd-specs {
  color: var(--smuted);
}
.gd-thumbs {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}
.gd-thumbs img {
  width: 3.2rem;
  height: 3.2rem;
  object-fit: cover;
  border-radius: var(--r);
  border: 1px solid var(--sborder);
}
.gd-chats {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}
.gd-chat {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  padding: 0.1333rem 0.5333rem;
  border: 1px solid var(--sborder);
  border-radius: 66.6rem;
  color: var(--sfg);
  text-decoration: none;
}
.gd-chat:hover {
  border-color: var(--saccent);
}
</style>
