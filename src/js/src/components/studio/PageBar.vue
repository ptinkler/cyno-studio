<script setup lang="ts">
// A page's top bar, the same on every page (and like the chat's and the Media library's): ‹ back to where you
// came from, its title (with any count or tabs beside it), then the page's own buttons at the right.
defineEmits<{ back: [] }>()
</script>

<template>
  <header class="pbar">
    <button class="iconbtn back" type="button" aria-label="Back" @click="$emit('back')">
      <svg class="ic"><use href="#s-chevL" /></svg>
    </button>
    <h1><slot name="title"></slot></h1>
    <slot name="info"></slot>
    <span class="pbar-spacer"></span>
    <div class="pbar-actions"><slot></slot></div>
  </header>
</template>

<style scoped>
.pbar {
  display: flex;
  align-items: center;
  gap: 0.6667rem;
  min-height: 3.4667rem;
  padding: 0.6667rem 1.2rem 0.6667rem 0.6667rem;
  border-bottom: 1px solid var(--sborder2);
  background: var(--sbg);
}
h1 {
  display: flex;
  align-items: center;
  gap: 0.5333rem;
  min-width: 0;
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
}
h1 :deep(.ic) {
  color: var(--smuted);
}
.pbar-spacer {
  flex: 1;
}
.pbar-actions {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}
</style>
