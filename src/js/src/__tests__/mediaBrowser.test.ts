import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick } from 'vue'
import * as media from '../composables/mediaApi'
import { useMediaBrowser } from '../composables/useMediaBrowser'
import { libraryEntry } from './models'

vi.mock('../composables/mediaApi', async importOriginal => ({
  ...(await importOriginal<typeof media>()),
  fetchMediaPage: vi.fn(),
}))
const fetchPage = vi.mocked(media.fetchMediaPage)

const page = (ids: string[], fresh: boolean) => ({
  items: ids.map(id => libraryEntry({ id })),
  total: ids.length,
  choices: { models: [], chats: [] },
  counts: { image: ids.length, video: 0, audio: 0 },
  fresh,
})

function browse(options?: Parameters<typeof useMediaBrowser>[0]) {
  const scope = effectScope()
  const browser = scope.run(() => useMediaBrowser(options))
  if (!browser) throw new Error('no browser')
  return {
    browser,
    stop: (): void => {
      scope.stop()
    },
  }
}

beforeEach(() => {
  vi.useFakeTimers()
  fetchPage.mockReset()
})
afterEach(() => {
  vi.useRealTimers()
})

describe('useMediaBrowser', () => {
  it('shows an answer from a list still being rebuilt, then asks again for the fresh one', async () => {
    fetchPage.mockResolvedValueOnce(page(['a'], false)).mockResolvedValueOnce(page(['new', 'a'], true))
    const { browser, stop } = browse()
    await browser.load()
    expect(browser.items.value.map(i => i.id)).toEqual(['a'])
    await vi.advanceTimersByTimeAsync(1500)
    expect(fetchPage).toHaveBeenCalledTimes(2)
    expect(browser.items.value.map(i => i.id)).toEqual(['new', 'a'])
    await vi.advanceTimersByTimeAsync(5000)
    expect(fetchPage).toHaveBeenCalledTimes(2) // fresh: no more asking
    stop()
  })

  it('opens on what the place starts with, and Clear goes back to it', async () => {
    fetchPage.mockResolvedValue(page(['a'], true))
    const { browser, stop } = browse({ start: { source: 'generated' } })
    await browser.load()
    expect(fetchPage).toHaveBeenLastCalledWith(expect.objectContaining({ source: 'generated' }))
    expect(browser.filterCount.value).toBe(0) // the start is where it rests, not a filter you set
    browser.query.source = 'upload'
    expect(browser.filterCount.value).toBe(1)
    browser.clearFilters()
    expect(browser.query.source).toBe('generated')
    stop()
  })

  it('a filter asks at once, typing only after a pause', async () => {
    fetchPage.mockResolvedValue(page(['a'], true))
    const { browser, stop } = browse()
    await browser.load()
    browser.query.source = 'upload'
    await nextTick()
    expect(fetchPage).toHaveBeenCalledTimes(2)
    browser.query.q = 'f'
    await nextTick()
    browser.query.q = 'fox'
    await nextTick()
    expect(fetchPage).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(250)
    expect(fetchPage).toHaveBeenCalledTimes(3)
    expect(fetchPage.mock.calls[2]?.[0]).toMatchObject({ q: 'fox', source: 'upload' })
    stop()
  })
})
