<script setup lang="ts">
import InspectorSection from './InspectorSection.vue'
import SliderRow from './SliderRow.vue'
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
</script>

<template>
  <InspectorSection v-if="showAudioOpts" title="Audio options">
    <div v-if="has('voice')" class="orow">
      <label class="ifield">
        <span class="fcap">Voice</span>
        <select v-model="audioOpts.voice">
          <option value="">Pick one…</option>
          <option v-for="v in voices" :key="v.voiceId ?? v.voiceName ?? ''" :value="v.voiceId ?? ''">
            {{ voiceLabel(v) }}
          </option>
        </select>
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

    <template v-if="has('instrumental')">
      <div class="orow">
        <label class="audio"><input v-model="audioOpts.instrumental" type="checkbox" /> Instrumental</label>
        <label v-if="!audioOpts.instrumental" class="ifield">
          <span class="fcap">Vocals</span>
          <select v-model="audioOpts.vocal_gender">
            <option value="">Any</option>
            <option value="f">Female</option>
            <option value="m">Male</option>
          </select>
        </label>
      </div>
      <div v-if="has('lyrics')" class="orow">
        <label
          v-tip="
            has('style_required')
              ? 'Needed by this model; add a title for lyrics mode'
              : 'Style and title together: lyrics mode'
          "
          class="ifield"
        >
          <span class="fcap">Style</span>
          <input
            v-model="audioOpts.style"
            :placeholder="has('style_required') ? 'Required, e.g. synthwave' : 'e.g. synthwave'"
            :required="has('style_required')"
          />
        </label>
        <label class="ifield">
          <span class="fcap">Title</span>
          <input v-model="audioOpts.title" placeholder="Untitled" maxlength="80" />
        </label>
      </div>
      <div class="orow">
        <label class="ifield">
          <span class="fcap">Avoid</span>
          <input v-model="audioOpts.negative_prompt" placeholder="Styles to exclude" />
        </label>
        <label v-if="has('duration')" class="ifield">
          <span class="fcap">Length</span>
          <input v-model.number="audioOpts.duration" type="number" min="1" placeholder="Seconds" />
        </label>
      </div>
    </template>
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
.orow + .orow,
.orow + .tune,
.tune + .orow,
.aerr {
  margin-top: 0.5333rem;
}
.aerr {
  color: var(--sdanger);
  font-size: 0.8rem;
}
</style>
