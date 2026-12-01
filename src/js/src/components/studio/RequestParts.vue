<script setup lang="ts">
import HitText from './HitText.vue'
import type { Field, Part } from '../../utils/requestView'

// The pieces of one message or response: text, picture chips, tool calls and key: value lists
defineProps<{ parts: readonly Part[]; query: string }>()
const isLong = (field: Field): boolean => field[1].length > 80 || field[1].includes('\n')
</script>

<template>
  <div class="parts">
    <template v-for="(p, i) in parts" :key="i">
      <p v-if="p.kind === 'text'" class="txt"><HitText :text="p.text" :query="query" /></p>
      <span v-else-if="p.kind === 'image'" class="img"
        ><svg class="ic sm"><use href="#s-image" /></svg> <HitText :text="p.label" :query="query"
      /></span>
      <div v-else class="fields" :class="{ tool: p.kind === 'tool' }">
        <p v-if="p.kind === 'tool'" class="tname">
          <svg class="ic sm"><use href="#s-spark" /></svg> <HitText :text="p.name" :query="query" />
        </p>
        <dl>
          <div v-for="f in p.fields" :key="f[0]" :class="{ long: isLong(f) }">
            <dt><HitText :text="f[0]" :query="query" /></dt>
            <dd><HitText :text="f[1]" :query="query" /></dd>
          </div>
        </dl>
      </div>
    </template>
  </div>
</template>

<style scoped>
.parts {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.4rem;
  min-width: 0;
}
.txt {
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.5;
}
.img {
  display: inline-flex;
  align-items: center;
  gap: 0.2667rem;
  padding: 0.0667rem 0.5333rem;
  border: 1px solid var(--sborder);
  border-radius: 66.6rem;
  color: var(--smuted);
  font-size: 0.8rem;
}
.fields {
  width: 100%;
}
.fields.tool {
  padding: 0.4rem 0.6rem;
  border-left: 2px solid var(--saccent);
  background: var(--sbg2);
  border-radius: var(--r);
}
.tname {
  display: flex;
  align-items: center;
  gap: 0.3333rem;
  font-weight: 600;
  margin-bottom: 0.2667rem;
}
dl {
  display: flex;
  flex-direction: column;
  gap: 0.1333rem;
  margin: 0;
}
dl > div {
  display: flex;
  gap: 0.6667rem;
}
/* A long value (a prompt) gets the whole width under its name */
dl > div.long {
  flex-direction: column;
  gap: 0.0667rem;
}
dt {
  color: var(--sfaint);
  min-width: 8rem;
}
dd {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.5;
}
</style>
