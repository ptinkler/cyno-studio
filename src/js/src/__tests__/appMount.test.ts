/**
 * The whole app, mounted: App + the real router + StudioView, with the network stubbed. Unit tests mount
 * pieces in isolation and can't see a mistake in how StudioView wires its composables together (a use-before-
 * define in setup() once broke every page while all of them passed), so this walks every pane and fails on
 * any error or Vue warning.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { createApp, nextTick } from 'vue'
import { audioModel, imageModel, textModel, videoModel } from './models'

const MODELS = {
  text: [textModel({ id: 'openai/gpt-5', name: 'GPT-5', supports_tools: true, tags: ['vision', 'functions'] })],
  image: [imageModel({ id: 'pollo/seedream', name: 'Pollo: Seedream', tags: ['text2img'], aspect_ratios: ['1:1'] })],
  video: [
    videoModel({ id: 'pollo/seedance20fast', name: 'Pollo: Seedance', tags: ['img2vid', 'audio'], durations: [5, 10] }),
  ],
  audio: [audioModel({ id: 'pollo/elevenv3', name: 'Pollo: ElevenLabs', type: 'speech', options: ['voice'] })],
}

// What each endpoint the Studio calls on load answers; anything else gets an empty object
const ANSWERS: readonly (readonly [RegExp, unknown])[] = [
  [/\/api\/chat\/models/, MODELS],
  [/\/api\/chat\/status/, { openrouter: true, venice: false }],
  [/\/api\/chat\/conversations$/, { conversations: [] }],
  [/\/api\/chat\/spaces/, { spaces: [] }],
  [/\/api\/chat\/instructions/, { instructions: [], groups: [] }],
  [
    /\/api\/chat\/settings/,
    {
      title_model: null,
      check_pictures: false,
      model_favourites: {},
      presets: null,
    },
  ],
  [/\/api\/chat\/spend\/breakdown/, { days: 0, total_usd: 0, rows: [] }],
  [/\/api\/chat\/pollo-balance/, { availableCredits: 0, totalCredits: 0 }],
  [/\/api\/chat\/(library|favourites|generations\/active)/, { items: [] }],
  [/\/api\/chat\/request-log/, { entries: [] }],
  [/\/api\/characters/, { characters: [] }],
  [
    /\/api\/media/,
    { items: [], total: 0, offset: 0, choices: { models: [], chats: [] }, counts: { image: 0, video: 0, audio: 0 } },
  ],
  [/\/api\/auth\/providers/, { providers: [], open_signup: false, dev_login: false, user: null }],
  [/\/api\/keys/, { keys: {} }],
  [/\/api\/settings\/uploads/, { kind: 'default', host: '', selfhost_base: '' }],
  [/\/api\/chat\/credits/, { remaining: 0, total_credits: 0, total_usage: 0 }],
]
const answer = (url: string): unknown => ANSWERS.find(([re]) => re.test(url))?.[1] ?? {}

let problems: string[] = []
const report = (...parts: unknown[]): void => {
  problems.push(parts.map(String).join(' '))
}
const LOAD_MS = 60_000
beforeEach(async () => {
  problems = []
  vi.spyOn(console, 'error').mockImplementation(report)
  vi.spyOn(console, 'warn').mockImplementation(report)
  vi.stubGlobal(
    'fetch',
    vi.fn((url: unknown) =>
      Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: () => Promise.resolve(answer(String(url))),
        text: () => Promise.resolve(''),
      }),
    ),
  )
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: vi.fn() }))
  // Loading the whole app is slow on a busy machine: done here (after the stubs, which it reads), not on the test's clock
  await Promise.all([import('../App.vue'), import('../router'), import('../views/StudioView.vue')])
}, LOAD_MS)
afterEach(() => {
  vi.restoreAllMocks()
})

describe('the whole app', () => {
  it('opens every pane and the composer without an error or a warning', async () => {
    const router = (await import('../router')).default
    const App = (await import('../App.vue')).default
    const el = document.createElement('div')
    document.body.appendChild(el)
    const app = createApp(App)
    app.config.errorHandler = (e, _instance, info) => {
      problems.push(`${info}: ${e instanceof Error ? (e.stack ?? e.message) : String(e)}`)
    }
    app.use(router)
    app.mount(el)

    const composerShows = () =>
      vi.waitFor(() => {
        expect(document.querySelector('.compose')).not.toBeNull()
      })
    await composerShows() // past the start-up screen, so the panes below really open

    const panes = ['/', '/settings', '/tools', '/media', '/favourites', '/usage', '/characters']
    for (const path of [
      ...panes,
      '/instructions',
      '/presets',
      '/requests',
      '/space/1',
      '/abc123',
      '/abc123/gallery',
      '/',
    ]) {
      await router.push(path)
      await flushPromises()
      await nextTick()
    }
    await composerShows()
    expect(problems).toEqual([])
    app.unmount()
  })
})
