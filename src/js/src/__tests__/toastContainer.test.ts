/**
 * Tests for ToastContainer.
 */
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'

import ToastContainer from '../components/ToastContainer.vue'

describe('ToastContainer', () => {
  it('renders toasts', () => {
    const wrapper = mount(ToastContainer, {
      props: {
        toasts: [
          { id: 1, message: 'Success!', type: 'success' },
          { id: 2, message: 'Oops!', type: 'error' },
        ],
      },
    })
    expect(wrapper.text()).toContain('Success!')
    expect(wrapper.text()).toContain('Oops!')
  })

  it('renders empty when no toasts', () => {
    const wrapper = mount(ToastContainer, { props: { toasts: [] } })
    expect(wrapper.findAll('.toast')).toHaveLength(0)
  })

  it('emits remove on click', async () => {
    const wrapper = mount(ToastContainer, {
      props: {
        toasts: [{ id: 1, message: 'Click me', type: 'success' }],
      },
    })
    await wrapper.find('.toast').trigger('click')
    expect(wrapper.emitted('remove')).toBeTruthy()
    expect(wrapper.emitted('remove')?.[0]).toEqual([1])
  })

  it('shows correct icons for types', () => {
    const wrapper = mount(ToastContainer, {
      props: {
        toasts: [
          { id: 1, message: 'ok', type: 'success' },
          { id: 2, message: 'bad', type: 'error' },
          { id: 3, message: 'info', type: 'info' },
        ],
      },
    })
    const icons = wrapper.findAll('.toast-icon')
    expect(icons.map(i => i.find('use').attributes('href'))).toEqual(['#s-check', '#s-warn', '#s-info'])
  })
})
