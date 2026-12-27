// Test setup for Vitest
import { enableAutoUnmount } from '@vue/test-utils'

// Wrappers attached to document.body are removed after each test
enableAutoUnmount(afterEach)

// Mock localStorage
const localStorageMock = (() => {
  let store: Record<string, string> = {}
  return {
    getItem: (key: string): string | null => store[key] ?? null,
    setItem: (key: string, value: unknown): void => {
      store[key] = String(value)
    },
    removeItem: (key: string): void => {
      Reflect.deleteProperty(store, key)
    },
    clear: (): void => {
      store = {}
    },
    get length(): number {
      return Object.keys(store).length
    },
    key: (index: number): string | null => Object.keys(store)[index] ?? null,
  }
})()

// vi.stubGlobal installs reliably whether or not jsdom already defined
// localStorage as a non-configurable property (a plain defineProperty threw
// there, aborting setup and leaving tests with no localStorage).
vi.stubGlobal('localStorage', localStorageMock)

// jsdom has no ResizeObserver (the chat follows new content with one)
vi.stubGlobal(
  'ResizeObserver',
  class {
    observe = vi.fn()
    unobserve = vi.fn()
    disconnect = vi.fn()
  },
)

// jsdom lays nothing out, so it has no scrollIntoView (the request log's find scrolls to each match)
Element.prototype.scrollIntoView = vi.fn()

// jsdom has no matchMedia (media-chrome's player controls ask what the browser can do as they load)
vi.stubGlobal('matchMedia', (query: string) => ({
  matches: false,
  media: query,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
}))

// jsdom's track lists can't be listened to (media-chrome's player listens to them as it starts)
for (const name of ['textTracks', 'audioTracks', 'videoTracks']) {
  const none = Object.assign([], { addEventListener: () => undefined, removeEventListener: () => undefined })
  Object.defineProperty(HTMLMediaElement.prototype, name, { configurable: true, get: () => none })
}
