import { computed, onScopeDispose, reactive, ref, watch } from 'vue'
import type { LibraryEntry } from './mediaApi'
import { fetchMediaPage, mediaDownloadUrl } from './mediaApi'
import { favouriteChatMedia } from './chatMediaApi'
import { readStored, writeStored } from '../utils/storage'

// The media library as a page of tiles: the Media page, thread galleries, Favourites and the media picker all browse
// it this way. One tab
// (pictures, videos or sound), the toolbar's search, order and filters, and server-side paging. A change of query empties
// the grid at once (so it's plain something is happening); the server may answer from a list it is still rebuilding
// (`fresh: false`), and then the same page is asked for again shortly, quietly, to bring in anything new.

export type MediaTab = 'image' | 'video' | 'audio'

/** What the toolbar sets: the search, the order and every filter ('all' / '' = any). */
export interface MediaQuery {
  q: string
  sort: string
  favsOnly: boolean
  source: string
  origin: string
  model: string
  chat: string
  when: string
  provider: string
  cost: string
  shape: string
  length: string
}

export const NEWEST = 'date-desc'
const PAGE = 30
const SEARCH_DELAY_MS = 250
const STALE_RETRY_MS = 1500
const STALE_RETRIES = 8

/** The toolbar's resting state: nothing filtered, newest first. */
export const restingQuery = (): MediaQuery => ({
  q: '',
  sort: NEWEST,
  favsOnly: false,
  source: 'all',
  origin: 'all',
  model: '',
  chat: '',
  when: 'all',
  provider: 'all',
  cost: 'all',
  shape: 'all',
  length: 'all',
})

const FILTERS = ['source', 'origin', 'model', 'chat', 'when', 'provider', 'cost', 'shape', 'length'] as const

/** How many filters in the popover differ from where this place rests (the search, order and ☆ have their own
 * controls). `rest`: what the place opens on, e.g. the picker's uploads, which isn't a filter you set. */
export const filtersSet = (query: MediaQuery, rest: Partial<MediaQuery> = {}): number => {
  const base = { ...restingQuery(), ...rest }
  return FILTERS.filter(k => query[k] !== base[k]).length
}

interface BrowserOptions {
  /** localStorage key the open tab is remembered under (none: it opens on the first tab). */
  rememberTab?: string | undefined
  /** Fixed for this place and not offered in the toolbar: a gallery is one chat, Favourites is starred only. */
  scope?: Partial<MediaQuery> | undefined
  /** What the place opens on and Clear goes back to (a thread's gallery: what it generated); still changeable. */
  start?: Partial<MediaQuery> | undefined
}

export function useMediaBrowser({ rememberTab, scope = {}, start: opensOn = {} }: BrowserOptions = {}) {
  const stored = rememberTab ? readStored(rememberTab) : null
  const tab = ref<MediaTab>(stored === 'video' || stored === 'audio' ? stored : 'image')
  const query = reactive<MediaQuery>({ ...restingQuery(), ...opensOn })
  const items = ref<LibraryEntry[]>([])
  const total = ref(0)
  const counts = ref<Record<MediaTab, number>>({ image: 0, video: 0, audio: 0 })
  // The models and chats the filters offer, from the whole library (sent with each page)
  const choices = ref<{ models: string[]; chats: { id: string; title: string }[] }>({ models: [], chats: [] })
  const loading = ref(false)
  const hasMore = computed(() => items.value.length < total.value)
  const rest = ref<Partial<MediaQuery>>(opensOn) // what this place opens on: Clear goes back to it
  const filterCount = computed(() => filtersSet(query, rest.value))

  // The list's filters and order, as the API takes them
  function filterParams() {
    const q = { ...query, ...scope }
    const [by = 'date', way = 'desc'] = q.sort.split('-')
    return {
      q: q.q.trim(),
      kind: tab.value,
      source: q.source,
      origin: q.origin,
      model: q.model,
      conversation: q.chat,
      when: q.when,
      provider: q.provider,
      cost: q.cost,
      shape: q.shape,
      length: tab.value === 'video' ? q.length : 'all',
      favourites: q.favsOnly || null,
      ...(q.sort === NEWEST ? {} : { sort: by, desc: way === 'desc' }),
    }
  }
  const params = (offset: number, limit: number) => ({ offset, limit, ...filterParams() })

  let seq = 0 // the latest query: an answer to an older one is dropped
  let staleTimer: ReturnType<typeof setTimeout> | undefined
  let searchTimer: ReturnType<typeof setTimeout> | undefined
  let staleTries = 0
  // The query the grid shows, whole and without the search text (a change of search alone waits for a pause)
  const keyOf = (): string => JSON.stringify(params(0, 0))
  const keyWithoutSearch = (): string => JSON.stringify({ ...params(0, 0), q: '' })
  let loadedKey = ''
  let loadedWithoutSearch = ''

  async function fetchFirst(limit: number): Promise<void> {
    const mine = seq
    const page = await fetchMediaPage(params(0, limit))
    if (mine !== seq) return
    items.value = page.items
    total.value = page.total
    choices.value = page.choices
    counts.value = page.counts
    clearTimeout(staleTimer)
    if (!page.fresh && staleTries < STALE_RETRIES) {
      staleTries++
      staleTimer = setTimeout(() => void fetchFirst(Math.max(PAGE, items.value.length)), STALE_RETRY_MS)
    }
  }

  // `loading` follows the latest ask: one superseded (a refresh while the first page comes) must not leave it on
  async function ask(limit: number): Promise<void> {
    const mine = ++seq
    staleTries = 0
    try {
      await fetchFirst(limit)
    } finally {
      if (mine === seq) loading.value = false
    }
  }

  /** Ask for the first page of the current query, emptying the grid while it comes. */
  async function load(): Promise<void> {
    clearTimeout(searchTimer)
    loadedKey = keyOf()
    loadedWithoutSearch = keyWithoutSearch()
    items.value = []
    total.value = 0
    loading.value = true
    await ask(PAGE)
  }

  /** Ask again for what is shown, without emptying the grid (something new was made or removed elsewhere). */
  async function refresh(): Promise<void> {
    await ask(Math.max(PAGE, items.value.length))
  }

  let paging = false // a next page is on its way: asking again would fetch the same one twice
  async function loadMore(): Promise<void> {
    if (!hasMore.value || loading.value || paging) return
    paging = true
    const mine = seq
    try {
      const page = await fetchMediaPage(params(items.value.length, PAGE))
      if (mine !== seq) return
      const have = new Set(items.value.map(i => i.id))
      items.value = [...items.value, ...page.items.filter(i => !have.has(i.id))]
    } finally {
      paging = false
    }
  }

  function clearFilters(): void {
    const { q, sort, favsOnly } = query
    Object.assign(query, restingQuery(), rest.value, { q, sort, favsOnly })
  }

  /** Open on `start` (the picker, each time it opens), resting on `base`, then load. */
  function reset(start: Partial<MediaQuery> = {}, startTab: MediaTab = 'image', base = start): void {
    rest.value = base
    Object.assign(query, restingQuery(), start)
    tab.value = startTab
    void load()
  }

  /** New uploads: shown at the top straight away; one uploaded before moves up to the top. */
  function showUploaded(added: readonly LibraryEntry[]): void {
    const mine = added.filter(i => i.kind === tab.value)
    const ids = new Set(mine.map(i => i.id))
    const fresh = mine.filter(i => !items.value.some(x => x.id === i.id))
    for (const i of fresh) if (i.kind === 'image' || i.kind === 'video') counts.value[i.kind]++
    items.value = [...mine, ...items.value.filter(i => !ids.has(i.id))]
    total.value += fresh.length
  }

  /** Take deleted items out of the grid and the counts straight away. */
  function removeItems(ids: ReadonlySet<string>): void {
    for (const i of items.value) if (ids.has(i.id) && (i.kind === 'image' || i.kind === 'video')) counts.value[i.kind]--
    const left = items.value.filter(i => !ids.has(i.id))
    total.value -= items.value.length - left.length
    items.value = left
  }

  /** Show a tile starred or not; one that no longer belongs (unstarred while showing favourites) leaves. */
  function setFavourite(id: string, next: boolean): void {
    items.value = items.value.map(i => (i.id === id ? { ...i, favourite: next } : i))
    if ((query.favsOnly || scope.favsOnly) && !next) removeItems(new Set([id]))
  }

  /** ☆ on a tile: star or unstar what a chat made. */
  async function favourite(item: LibraryEntry): Promise<void> {
    if (item.message_id == null || !item.media_id) return
    const next = !item.favourite
    await favouriteChatMedia(item.message_id, item.media_id, next)
    setFavourite(item.id, next)
  }

  // Pictures have no length: leaving videos on a length order goes back to newest first (before the query is read)
  watch(
    tab,
    t => {
      if (rememberTab) writeStored(rememberTab, t)
      if (t === 'image' && query.sort.startsWith('length')) query.sort = NEWEST
    },
    { flush: 'sync' },
  )
  // Any tab, filter or order change asks again at once; typing waits for a pause; what's loaded already isn't asked
  watch(keyOf, key => {
    clearTimeout(searchTimer)
    if (key === loadedKey) return
    if (keyWithoutSearch() === loadedWithoutSearch) searchTimer = setTimeout(() => void load(), SEARCH_DELAY_MS)
    else void load()
  })
  onScopeDispose(() => {
    clearTimeout(searchTimer)
    clearTimeout(staleTimer)
  })

  // The list as it is filtered now, as a zip
  const downloadUrl = (layout: 'folders' | 'flat'): string => mediaDownloadUrl(filterParams(), layout)

  return {
    tab,
    query,
    downloadUrl,
    items,
    total,
    counts,
    choices,
    loading,
    hasMore,
    filterCount,
    rest,
    load,
    refresh,
    loadMore,
    clearFilters,
    reset,
    showUploaded,
    removeItems,
    setFavourite,
    favourite,
  }
}
