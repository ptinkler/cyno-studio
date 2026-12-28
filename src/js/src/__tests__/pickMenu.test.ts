/** The app's dropdown: opens a list, picks by click or keyboard, and never shows an empty box. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import PickMenu from '../components/PickMenu.vue'
import { withDefault } from '../utils/pickOptions'

const options = withDefault('Auto', ['16:9', '9:16', '4:3'])
const mounted = (modelValue: string, props = {}) =>
  mount(PickMenu, { props: { modelValue, options, label: 'Ratio', ...props }, attachTo: document.body })
let w: ReturnType<typeof mounted>
const list = () => document.querySelector('[role="listbox"]')
const items = () => [...document.querySelectorAll<HTMLElement>('[role="option"]')]
const show = (modelValue: string, props = {}) => {
  w = mounted(modelValue, props)
  return w.find('button')
}

describe('PickMenu', () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn() // jsdom has none
  })
  afterEach(() => {
    w.unmount()
  })

  it('shows the choice, and a value not on offer as itself', () => {
    expect(show('').text()).toBe('Auto')
    w.unmount()
    expect(show('adaptive').text()).toBe('adaptive')
  })

  it('opens on a click and picks on a click', async () => {
    const button = show('16:9')
    await button.trigger('click')
    expect(items().map(i => i.textContent.trim())).toEqual(['Auto', '16:9', '9:16', '4:3'])
    expect(items()[1]?.getAttribute('aria-selected')).toBe('true')
    items()[2]?.click()
    await nextTick()
    expect(w.emitted('update:modelValue')).toEqual([['9:16']])
    expect(list()).toBeNull()
  })

  it('works from the keyboard: arrows, typing, Enter', async () => {
    const button = show('')
    await button.trigger('keydown', { key: 'ArrowDown' }) // opens
    await button.trigger('keydown', { key: 'ArrowDown' })
    await button.trigger('keydown', { key: 'Enter' })
    await button.trigger('keydown', { key: '4' }) // opens at 4:3
    await button.trigger('keydown', { key: 'Enter' })
    expect(w.emitted('update:modelValue')).toEqual([['16:9'], ['4:3']])
  })

  it('Escape closes only the list, and leaving the button closes it too', async () => {
    const outer = vi.fn()
    window.addEventListener('keydown', outer)
    const button = show('')
    await button.trigger('click')
    await button.trigger('keydown', { key: 'Escape' })
    window.removeEventListener('keydown', outer)
    expect(list()).toBeNull()
    expect(outer).not.toHaveBeenCalled()
    await button.trigger('click')
    await button.trigger('blur')
    expect(list()).toBeNull()
  })

  it('does not open while disabled', async () => {
    await show('', { disabled: true }).trigger('click')
    expect(list()).toBeNull()
  })
})
