import { mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, ref, withDirectives } from 'vue'
import { describe, expect, it } from 'vitest'
import { vSafeHtml } from '../directives/safeHtml'

function mountMarkup(markup = ref('')) {
  const Box = defineComponent({
    render: () => withDirectives(h('div'), [[vSafeHtml, markup.value]]),
  })
  return { w: mount(Box), markup }
}

describe('v-safe-html', () => {
  it('shows harmless markup', () => {
    const { w } = mountMarkup(ref('<p>hello <strong>there</strong></p>'))
    expect(w.html()).toContain('<strong>there</strong>')
  })

  it('strips script and event handlers', () => {
    const { w } = mountMarkup(ref('<p onclick="x()">hi</p><script>alert(1)</script><img src=x onerror="alert(2)">'))
    expect(w.html()).not.toContain('script')
    expect(w.html()).not.toContain('onclick')
    expect(w.html()).not.toContain('onerror')
    expect(w.text()).toContain('hi')
  })

  it('opens links in a new tab without a handle back', () => {
    const { w } = mountMarkup(ref('<a href="https://example.com/">go</a>'))
    const a = w.get('a')
    expect(a.attributes('target')).toBe('_blank')
    expect(a.attributes('rel')).toBe('noopener noreferrer')
  })

  it('cleans new markup when it changes', async () => {
    const { w, markup } = mountMarkup(ref('<p>one</p>'))
    markup.value = '<p>two</p><script>alert(1)</script>'
    await nextTick()
    expect(w.text()).toBe('two')
    expect(w.html()).not.toContain('script')
  })
})
