<script setup lang="ts">
import { computed } from 'vue'

// Text with every match of `query` marked (case-insensitive), for the search in a request's detail
const props = defineProps<{ text: string; query: string }>()

const pieces = computed(() => {
  const q = props.query.trim().toLowerCase()
  if (!q) return [{ text: props.text, hit: false }]
  const out: { text: string; hit: boolean }[] = []
  const lower = props.text.toLowerCase()
  let from = 0
  for (let at = lower.indexOf(q); at !== -1; at = lower.indexOf(q, at + q.length)) {
    if (at > from) out.push({ text: props.text.slice(from, at), hit: false })
    out.push({ text: props.text.slice(at, at + q.length), hit: true })
    from = at + q.length
  }
  if (from < props.text.length) out.push({ text: props.text.slice(from), hit: false })
  return out
})
</script>

<template>
  <template v-for="(p, i) in pieces" :key="i"
    ><mark v-if="p.hit" class="hit">{{ p.text }}</mark
    ><template v-else>{{ p.text }}</template></template
  >
</template>
