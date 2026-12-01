/**
 * Audio tuning (speed, volume, pitch) as sliders: the value always shows; a notch marks the model's default, where unset rests; moving one sets
 * it; Reset clears all three.
 */
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { computed, reactive } from 'vue'
import StudioAudioOptions from '../components/studio/StudioAudioOptions.vue'
import { composerSettingsKey } from '../injection'
import { defaultAudioOpts } from '../composables/composerPrefs'

function make() {
  const audioOpts = reactive(defaultAudioOpts())
  const settings = {
    audioOpts,
    audioInfo: computed(() => ({ options: ['tuning'] })),
    showAudioOpts: computed(() => true),
  }
  const w = mount(StudioAudioOptions, { global: { provide: { [composerSettingsKey as symbol]: settings } } })
  return { w, audioOpts }
}

describe('audio tuning sliders', () => {
  it('rests at the defaults and says so', () => {
    const { w } = make()
    const sliders = w.findAll('input[type="range"]')
    expect(sliders.map(s => (s.element as HTMLInputElement).value)).toEqual(['1', '1', '0'])
    expect(w.findAll('.sval').map(s => s.text())).toEqual(['1.0×', '1.0×', '0'])
    expect(w.findAll('.notch').map(n => n.attributes('style'))).toEqual([
      '--at: 33.33333333333333%;',
      '--at: 33.33333333333333%;',
      '--at: 50%;',
    ])
    expect(w.find('.linkbtn').exists()).toBe(false)
  })

  it('sets a value from the slider and shows it', async () => {
    const { w, audioOpts } = make()
    await w.findAll('input[type="range"]')[2]?.setValue('3')
    expect(audioOpts.pitch).toBe(3)
    expect(w.findAll('.sval')[2]?.text()).toBe('+3')
    await w.findAll('input[type="range"]')[0]?.setValue('1.5')
    expect(w.findAll('.sval')[0]?.text()).toBe('1.5×')
  })

  it('Reset puts all three back to the defaults', async () => {
    const { w, audioOpts } = make()
    await w.findAll('input[type="range"]')[1]?.setValue('0.7')
    await w.find('.linkbtn').trigger('click')
    expect([audioOpts.speed, audioOpts.volume, audioOpts.pitch]).toEqual([null, null, null])
  })
})
