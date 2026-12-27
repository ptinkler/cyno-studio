import { mount } from '@vue/test-utils'
import { defineComponent, h, ref, withDirectives } from 'vue'
import { describe, expect, it } from 'vitest'
import { vRatio } from '../directives/ratio'
import { ratioLabel } from '../utils/ratio'

describe('ratioLabel', () => {
  it.each([
    [1024, 1024, '1:1'],
    [1920, 1080, '16:9'],
    [1344, 768, '16:9'],
    [768, 1344, '9:16'],
    [896, 1200, '3:4'],
    [832, 1248, '2:3'],
    [2560, 1080, '21:9'],
    [6000, 2000, '3:1'],
    [1000, 3250, '1:3.25'],
    [0, 0, ''],
  ])('%i × %i is %s', (width, height, label) => {
    expect(ratioLabel(width, height)).toBe(label)
  })
})

describe('v-ratio', () => {
  const load = (img: Element, width: number, height: number): void => {
    Object.defineProperties(img, {
      naturalWidth: { value: width, configurable: true },
      naturalHeight: { value: height, configurable: true },
    })
    img.dispatchEvent(new Event('load'))
  }

  it('labels the box once its picture has loaded, and follows the picture', async () => {
    const shown = ref(true)
    const Box = defineComponent({
      render: () => withDirectives(h('div', shown.value ? [h('img'), h('p', [h('img')])] : []), [[vRatio]]),
    })
    const w = mount(Box)
    const [main, other] = w.findAll('img')
    if (!main || !other) throw new Error('no pictures')
    expect(w.attributes('data-ratio')).toBeUndefined()
    load(main.element, 1920, 1080)
    expect(w.attributes('data-ratio')).toBe('16:9')
    load(other.element, 100, 100) // a small picture elsewhere in the box says nothing about this one
    expect(w.attributes('data-ratio')).toBe('16:9')
    load(main.element, 768, 1024)
    expect(w.attributes('data-ratio')).toBe('3:4')
    shown.value = false
    await w.vm.$nextTick()
    expect(w.attributes('data-ratio')).toBeUndefined()
  })
})
