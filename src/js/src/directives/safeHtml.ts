import DOMPurify from 'dompurify'
import type { Directive } from 'vue'

// `v-safe-html="markup"`: puts markup into the element after DOMPurify has cleaned it, so markup that came from a
// model or a provider can never reach the page unsanitised. Use it instead of `v-html`, which trusts its input.

// A link opens in a new tab (the chat is not left behind), and that page gets no handle back to this one
DOMPurify.addHook('afterSanitizeAttributes', node => {
  if (node.tagName === 'A' && node.hasAttribute('href')) {
    node.setAttribute('target', '_blank')
    node.setAttribute('rel', 'noopener noreferrer')
  }
})

function fill(el: HTMLElement, markup: string): void {
  el.innerHTML = DOMPurify.sanitize(markup)
}

export const vSafeHtml: Directive<HTMLElement, string> = {
  mounted: (el, { value }) => {
    fill(el, value)
  },
  updated: (el, { value, oldValue }) => {
    if (value !== oldValue) fill(el, value)
  },
}
