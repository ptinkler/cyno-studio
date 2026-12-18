<script setup lang="ts">
import { computed, ref } from 'vue'
import { vTip } from '../../directives/tip'
import { useDropdown } from '../../composables/useDropdown'

// The library's download button: what the list shows now (its tab, filters and search) as one zip, in a folder per
// chat or all in one
const props = defineProps<{
  /** How many files the list holds under its filters. */
  count: number
  /** The zip's address for a layout. */
  url: (layout: 'folders' | 'flat') => string
}>()
const layout = ref<'folders' | 'flat'>('folders')
const href = computed(() => props.url(layout.value))
const { open, root, toggle, close } = useDropdown()
</script>

<template>
  <div ref="root" class="dlmenu">
    <button
      v-tip="'Download these'"
      class="iconbtn boxed"
      :class="{ on: open }"
      aria-label="Download these"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click="toggle"
    >
      <svg class="ic"><use href="#s-download" /></svg>
    </button>
    <div v-if="open" class="pop dlpop" role="dialog" aria-label="Download these">
      <div class="pop-title">What's shown, as a zip</div>
      <div class="seg" role="group" aria-label="Layout">
        <button :class="{ on: layout === 'folders' }" :aria-pressed="layout === 'folders'" @click="layout = 'folders'">
          Folder per chat
        </button>
        <button :class="{ on: layout === 'flat' }" :aria-pressed="layout === 'flat'" @click="layout = 'flat'">
          One folder
        </button>
      </div>
      <a class="btn btn-primary btn-sm" :href="href" download @click="close"
        >Download {{ count }} file{{ count === 1 ? '' : 's' }}</a
      >
    </div>
  </div>
</template>

<style scoped>
.dlmenu {
  position: relative;
}
.dlpop {
  position: absolute;
  top: calc(100% + 0.4rem);
  right: 0;
  z-index: var(--z-popover);
  width: max-content;
  display: flex;
  flex-direction: column;
  gap: 0.5333rem;
  padding: 0.6rem 0.8rem;
}
.dlpop .btn {
  align-self: flex-end;
}
</style>
