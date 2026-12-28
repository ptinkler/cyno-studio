<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { composerSettingsKey, injectRequired } from '../../injection'
import PickMenu from '../PickMenu.vue'
import { withDefault } from '../../utils/pickOptions'
import { fetchVideoStyles } from '../../composables/chatToolsApi'

// A video model's mode: a fixed list (an upscale kind, fast/pro), or a style from Pollo's style list (video to video)
type Style = Awaited<ReturnType<typeof fetchVideoStyles>>['styles'][number]

const { videoOpts, videoInfo, showVideoOpts } = injectRequired(composerSettingsKey)
const modes = computed(() => videoInfo.value?.modes ?? [])
const wantStyles = computed(() => showVideoOpts.value && !!videoInfo.value?.styles)

// Pollo's style list, loaded once the first time a style-picking model is shown
const styles = ref<Style[]>([])
const stylesError = ref('')
const styleOptions = computed(() => [
  { value: '', label: 'Pick one…' },
  ...styles.value.map(s => ({ value: s.code, label: s.label ?? s.code })),
])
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
  <label v-if="wantStyles" class="ofield">
    <span>Style</span>
    <PickMenu v-model="videoOpts.mode" bare label="Style" :options="styleOptions" />
  </label>
  <label v-else-if="modes.length" class="ofield">
    <span>Mode</span>
    <PickMenu v-model="videoOpts.mode" bare label="Mode" :options="withDefault('Model default', modes)" />
  </label>
  <div v-if="stylesError" class="merr">{{ stylesError }}</div>
</template>

<style scoped>
.merr {
  padding: 0.4rem 0.6667rem;
  color: var(--sdanger);
  font-size: 0.8rem;
}
</style>
