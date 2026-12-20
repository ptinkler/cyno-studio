import { onBeforeUnmount, watch } from 'vue'
import type { Ref } from 'vue'

// Open dialogs' Esc handlers, newest last, shared by every dialog on the page: Esc closes only the top one
// (a picker or confirm opened from inside another dialog mustn't close both)
const stack: ((event: KeyboardEvent) => void)[] = []

/** Call `onEscape` when Esc is pressed while this dialog is open and on top of every other open one. */
export function useEscapeStack(open: Readonly<Ref<boolean>>, onEscape: () => void): void {
  function onKey(event: KeyboardEvent): void {
    if (event.key === 'Escape' && stack.at(-1) === onKey) onEscape()
  }
  function release(): void {
    window.removeEventListener('keydown', onKey)
    const i = stack.indexOf(onKey)
    if (i !== -1) stack.splice(i, 1)
  }
  watch(
    open,
    isOpen => {
      if (isOpen) {
        stack.push(onKey)
        window.addEventListener('keydown', onKey)
      } else release()
    },
    { immediate: true },
  )
  onBeforeUnmount(release)
}
