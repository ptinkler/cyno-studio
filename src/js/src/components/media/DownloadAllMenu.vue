<script setup lang="ts">
import { computed, ref } from 'vue'
import { vTip } from '../../directives/tip'
import { useDropdown } from '../../composables/useDropdown'
import { downloadAllMediaUrl } from '../../composables/mediaApi'

// The Media page's download-everything button: every picture, video and sound (orphans too, never chat text) as one
// zip, in a folder per chat or all in one, uploads only when ticked
const layout = ref<'folders' | 'flat'>('folders')
const uploads = ref(false)
const href = computed(() => downloadAllMediaUrl(layout.value, uploads.value))
const { open, root, toggle, close } = useDropdown()
</script>

<template>
  <div ref="root" class="dlall">
    <button
      v-tip="'Download all media'"
      class="iconbtn boxed"
      :class="{ on: open }"
      aria-label="Download all media"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click="toggle"
    >
      <svg class="ic"><use href="#s-download" /></svg>
    </button>
    <div v-if="open" class="pop dlpop" role="dialog" aria-label="Download all media">
      <div class="pop-title">All media as a zip</div>
      <div class="seg" role="group" aria-label="Layout">
        <button :class="{ on: layout === 'folders' }" :aria-pressed="layout === 'folders'" @click="layout = 'folders'">
          Folder per chat
        </button>
        <button :class="{ on: layout === 'flat' }" :aria-pressed="layout === 'flat'" @click="layout = 'flat'">
          One folder
        </button>
      </div>
      <label class="dlcheck"><input v-model="uploads" type="checkbox" /> Include uploads</label>
      <a class="btn btn-primary btn-sm" :href="href" download @click="close">Download</a>
    </div>
  </div>
</template>

<style scoped>
.dlall {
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
.dlcheck {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}
.dlpop .btn {
  align-self: flex-end;
}
</style>
