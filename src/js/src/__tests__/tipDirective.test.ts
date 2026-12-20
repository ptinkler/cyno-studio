import { mount } from '@vue/test-utils'
import { defineComponent, h, ref, withDirectives } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TIP_DELAY_MS, vTip } from '../directives/tip'

const bubble = () => document.querySelector<HTMLElement>('#tip-bubble')
const shown = () => (bubble() && !bubble()?.hidden ? bubble()?.textContent : null)

function mountButton(text = ref<string | null>('Rename'), onClick = vi.fn()) {
  const Button = defineComponent({
    render: () => withDirectives(h('button', { type: 'button', onClick }, 'x'), [[vTip, text.value]]),
  })
  return { w: mount(Button, { attachTo: document.body }), text, onClick }
}

// A finger on the element, the way a phone reports it
const touch = (type: string, x = 0, y = 0): PointerEvent =>
  new PointerEvent(type, { pointerType: 'touch', clientX: x, clientY: y, bubbles: true })

describe('v-tip', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
    document.body.innerHTML = ''
  })
  // A hover shows the tip once the pointer has rested a moment
  async function hover(w: ReturnType<typeof mountButton>['w']): Promise<void> {
    await w.trigger('mouseenter')
    vi.advanceTimersByTime(TIP_DELAY_MS)
  }

  it('opens on hover after a moment, and closes on leave', async () => {
    const { w } = mountButton()
    await w.trigger('mouseenter')
    expect(shown()).toBeNull() // passing over shows nothing
    vi.advanceTimersByTime(TIP_DELAY_MS)
    expect(shown()).toBe('Rename')
    await w.trigger('mouseleave')
    expect(shown()).toBeNull()
  })

  it('opens on keyboard focus, describes the element, and closes on Escape', async () => {
    const { w } = mountButton()
    await w.trigger('focus')
    expect(shown()).toBe('Rename')
    expect(w.attributes('aria-describedby')).toBe('tip-bubble')
    await w.trigger('keydown', { key: 'Escape' })
    expect(shown()).toBeNull()
    expect(w.attributes('aria-describedby')).toBeUndefined()
  })

  it('closes when the button is pressed, since that does its own action', async () => {
    const { w } = mountButton()
    await hover(w)
    await w.trigger('click')
    expect(shown()).toBeNull()
  })

  it('leaves the text as data-tip and follows a changing value', async () => {
    const { w, text } = mountButton()
    expect(w.attributes('data-tip')).toBe('Rename')
    text.value = 'Pin'
    await w.vm.$nextTick()
    expect(w.attributes('data-tip')).toBe('Pin')
  })

  it('shows nothing for an empty value', async () => {
    const { w } = mountButton(ref(null))
    await hover(w)
    expect(shown()).toBeNull()
    expect(w.attributes('data-tip')).toBeUndefined()
  })

  it('closes when its element goes away', async () => {
    const { w } = mountButton()
    await hover(w)
    w.unmount()
    expect(shown()).toBeNull()
  })

  it('shows nothing when the pointer leaves before the moment is up', async () => {
    const { w } = mountButton()
    await w.trigger('mouseenter')
    await w.trigger('mouseleave')
    vi.advanceTimersByTime(TIP_DELAY_MS)
    expect(shown()).toBeNull()
  })

  describe('on a touch screen', () => {
    it('a finger held still shows the tip, and the lift does not press the button', () => {
      const { w, onClick } = mountButton()
      const el = w.get('button').element
      el.dispatchEvent(touch('pointerdown'))
      vi.advanceTimersByTime(TIP_DELAY_MS)
      expect(shown()).toBe('Rename')
      el.dispatchEvent(touch('pointerup'))
      el.click()
      expect(onClick).not.toHaveBeenCalled()
      expect(shown()).toBe('Rename') // stays up to be read
    })

    it('a quick tap presses the button and shows nothing', () => {
      const { w, onClick } = mountButton()
      const el = w.get('button').element
      el.dispatchEvent(touch('pointerdown'))
      el.dispatchEvent(touch('pointerup'))
      el.click()
      vi.advanceTimersByTime(TIP_DELAY_MS)
      expect(onClick).toHaveBeenCalledOnce()
      expect(shown()).toBeNull()
    })

    it('a finger that moves (a scroll) shows nothing', () => {
      const { w } = mountButton()
      w.get('button').element.dispatchEvent(touch('pointerdown'))
      w.get('button').element.dispatchEvent(touch('pointermove', 0, 40))
      vi.advanceTimersByTime(TIP_DELAY_MS)
      expect(shown()).toBeNull()
    })

    it('a tap elsewhere hides the tip, and the next tap on the button presses it', () => {
      const { w, onClick } = mountButton()
      const el = w.get('button').element
      el.dispatchEvent(touch('pointerdown'))
      vi.advanceTimersByTime(TIP_DELAY_MS)
      el.dispatchEvent(touch('pointerup')) // this browser sent no click after the long press
      document.body.dispatchEvent(touch('pointerdown'))
      expect(shown()).toBeNull()
      el.dispatchEvent(touch('pointerdown'))
      el.dispatchEvent(touch('pointerup'))
      el.click()
      expect(onClick).toHaveBeenCalledOnce()
    })

    it('focus that a tap brings does not open the tip at once', async () => {
      const { w } = mountButton()
      w.get('button').element.dispatchEvent(touch('pointerdown'))
      await w.trigger('focus')
      expect(shown()).toBeNull()
    })
  })
})
