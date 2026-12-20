<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { composerSettingsKey, injectRequired } from '../../injection'
import { fetchVideoStyles } from '../../composables/chatToolsApi'

// A video model's mode: a fixed list (an upscale kind, fast/pro), or a style from Pollo's style list (video to video)
type Style = Awaited<ReturnType<typeof fetchVideoStyles>>['styles'][number]

const { videoOpts, videoInfo, showVideoOpts } = injectRequired(composerSettingsKey)
const modes = computed(() => videoInfo.value?.modes ?? [])
const wantStyles = computed(() => showVideoOpts.value && !!videoInfo.value?.styles)

// Pollo's style list, loaded once the first time a style-picking model is shown
const styles = ref<Style[]>([])
const stylesError = ref('')
watch(
  wantStyles,
  async want => {
    if (!want || styles.value.length) return
    try {
      styles.value = (await fetchVideoStyles()).styles
      stylesError.value = ''
    } catch (e) {
      stylesError.value = (e instanceof Error && e.message) || 'Could not load styles'
    }
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="wantStyles" class="orow">
    <label class="ifield">
      <span class="fcap">Style</span>
      <select v-model="videoOpts.mode">
        <option value="">Pick one…</option>
        <option v-for="s in styles" :key="s.code" :value="s.code">{{ s.label || s.code }}</option>
      </select>
    </label>
  </div>
  <div v-else-if="modes.length" class="orow">
    <label class="ifield">
      <span class="fcap">Mode</span>
      <select v-model="videoOpts.mode">
        <option value="">Model default</option>
        <option v-for="m in modes" :key="m" :value="m">{{ m }}</option>
      </select>
    </label>
  </div>
  <div v-if="stylesError" class="merr">{{ stylesError }}</div>
</template>

<style scoped>
.orow,
.merr {
  margin-top: 0.5333rem;
}
.merr {
  color: var(--sdanger);
  font-size: 0.8rem;
}
</style>
