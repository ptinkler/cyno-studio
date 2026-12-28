<script setup lang="ts">
import InspectorSection from './InspectorSection.vue'
import SliderRow from './SliderRow.vue'
import PickMenu from '../PickMenu.vue'
import { vTip } from '../../directives/tip'
import { ref, computed, watch } from 'vue'
import { composerSettingsKey, injectRequired } from '../../injection'
import { fetchAudioVoices } from '../../composables/chatToolsApi'

type Voice = Awaited<ReturnType<typeof fetchAudioVoices>>['voices'][number]

const VOICE_PAGE = 100
const { audioOpts, audioInfo, showAudioOpts } = injectRequired(composerSettingsKey)
const has = (opt: string): boolean => !!audioInfo.value?.options.includes(opt)

// Pollo's voice list, loaded once the first time a voice-picking model is shown
const voices = ref<Voice[]>([])
const voicesError = ref('')
const wantVoices = computed(() => showAudioOpts.value && has('voice'))
watch(
  wantVoices,
  async want => {
    if (!want || voices.value.length) return
    try {
      voices.value = (await fetchAudioVoices(VOICE_PAGE)).voices
      voicesError.value = ''
    } catch (e) {
      voicesError.value = (e instanceof Error && e.message) || 'Could not load voices'
    }
  },
  { immediate: true },
)
const times = (v: number): string => `${v.toFixed(1)}×`
const semitones = (v: number): string => (v > 0 ? `+${String(v)}` : String(v))
const tuned = computed(() => [audioOpts.speed, audioOpts.volume, audioOpts.pitch].some(v => v !== null))
function resetTuning(): void {
  Object.assign(audioOpts, { speed: null, volume: null, pitch: null })
}
const voiceLabel = (voice: Voice): string => [voice.voiceName, voice.language, voice.gender].filter(Boolean).join(' · ')
const voiceOptions = computed(() => [
  { value: '', label: 'Pick one…' },
  ...voices.value.map(v => ({ value: v.voiceId ?? '', label: voiceLabel(v) })),
])
const VOCALS = [
  { value: '', label: 'Any' },
  { value: 'f', label: 'Female' },
  { value: 'm', label: 'Male' },
]
</script>

<template>
  <InspectorSection v-if="showAudioOpts" title="Audio options">
    <div v-if="has('voice')" class="olist">
      <label class="ofield">
        <span>Voice</span>
        <PickMenu v-model="audioOpts.voice" bare label="Voice" :options="voiceOptions" />
      </label>
    </div>
    <div v-if="voicesError" class="aerr">{{ voicesError }}</div>

    <div v-if="has('tuning')" class="tune">
      <div class="thead">
        <span class="fcap">Tuning</span>
        <button v-if="tuned" class="linkbtn" @click="resetTuning">Reset</button>
      </div>
      <SliderRow v-model="audioOpts.speed" label="Speed" :min="0.5" :max="2" :step="0.1" :rest="1" :format="times" />
      <SliderRow v-model="audioOpts.volume" label="Volume" :min="0.5" :max="2" :step="0.1" :rest="1" :format="times" />
      <SliderRow v-model="audioOpts.pitch" label="Pitch" :min="-12" :max="12" :step="1" :rest="0" :format="semitones" />
    </div>

    <div v-if="has('instrumental')" class="olist">
      <div class="ofield">
        <span>Instrumental</span>
        <div class="seg" role="group" aria-label="Instrumental">
          <button :class="{ on: audioOpts.instrumental }" @click="audioOpts.instrumental = true">On</button>
          <button :class="{ on: !audioOpts.instrumental }" @click="audioOpts.instrumental = false">Off</button>
        </div>
      </div>
      <label v-if="!audioOpts.instrumental" class="ofield">
        <span>Vocals</span>
        <PickMenu v-model="audioOpts.vocal_gender" bare label="Vocals" :options="VOCALS" />
      </label>
      <template v-if="has('lyrics')">
        <label
          v-tip="
            has('style_required')
              ? 'Needed by this model; add a title for lyrics mode'
              : 'Style and title together: lyrics mode'
          "
          class="ofield"
        >
          <span>Style</span>
          <input
            v-model="audioOpts.style"
            :placeholder="has('style_required') ? 'Required, e.g. synthwave' : 'e.g. synthwave'"
            :required="has('style_required')"
          />
        </label>
        <label class="ofield">
          <span>Title</span>
          <input v-model="audioOpts.title" placeholder="Untitled" maxlength="80" />
        </label>
      </template>
      <label class="ofield">
        <span>Avoid</span>
        <input v-model="audioOpts.negative_prompt" placeholder="Styles to exclude" />
      </label>
      <label v-if="has('duration')" class="ofield">
        <span>Length</span>
        <input v-model.number="audioOpts.duration" type="number" min="1" placeholder="Seconds" />
      </label>
    </div>
  </InspectorSection>
</template>

<style scoped>
.tune {
  padding-bottom: 0.2667rem;
  border: 1px solid var(--sborder);
  border-radius: var(--r);
  background: var(--spanel2);
}
.thead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.3333rem 0.6667rem 0;
}
.olist + .tune,
.tune + .olist,
.aerr {
  margin-top: 0.5333rem;
}
.aerr {
  color: var(--sdanger);
  font-size: 0.8rem;
}
</style>
