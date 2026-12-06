import { beforeEach, describe, it, expect } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { VueWrapper } from '@vue/test-utils'
import StudioRequestLog from '../components/studio/StudioRequestLog.vue'
import type { RequestLogEntry } from '../composables/chatFilesApi'
import { chatModelsKey } from '../injection'
import { fakeServer } from './fakeServer'
import { imageModel, textModel } from './models'

const entry = (given: Partial<RequestLogEntry>): RequestLogEntry => ({
  at: new Date(Date.now() - 5 * 60_000).toISOString(),
  provider: 'venice',
  method: 'POST',
  path: '/chat/completions',
  model: null,
  status: 200,
  seconds: 1.2,
  error: null,
  flags: null,
  request: { model: 'x', prompt: 'a lighthouse at dusk' },
  response: { ok: true },
  ...given,
})

const entries = [
  entry({ provider: 'venice', model: 'glm-5', path: '/chat/completions' }),
  entry({ provider: 'openrouter', model: 'a/img', path: '/images', status: 502, error: 'Bad gateway' }),
  entry({ provider: 'venice', model: 'glm-5', path: '/image/generate', status: 400 }),
]
const models = {
  text: [textModel({ id: 'venice/glm-5', name: 'Venice: GLM 5' })],
  image: [imageModel({ id: 'a/img', name: 'A: Picture One' })],
  video: [],
  audio: [],
}

const page = async (): Promise<VueWrapper> => {
  const w = mount(StudioRequestLog, {
    global: { provide: { [chatModelsKey as symbol]: models } },
    attachTo: document.body,
  })
  await flushPromises()
  return w
}
const rows = (w: VueWrapper): string[] => w.findAll('.entry .model').map(m => m.text())

beforeEach(() => {
  fakeServer(({ url }) => (url.includes('/request-log') ? { entries } : {}))
})

describe('StudioRequestLog', () => {
  it('names each call by its model, quietly ticks successes and shows failures with their code', async () => {
    const w = await page()
    expect(rows(w)).toEqual(['GLM 5', 'Picture One', 'GLM 5'])
    const statuses = w.findAll('.entry .status')
    expect(statuses[0]?.classes()).toContain('good')
    expect(statuses[0]?.text()).toBe('')
    expect(statuses[1]?.text()).toBe('502')
    expect(w.findAll('.entry .when')[0]?.text()).toBe('5 min ago')
    expect(w.find('.entry .err').text()).toBe('Bad gateway')
    w.unmount()
  })

  it('filters by failures, provider and model from one Filter popover', async () => {
    const w = await page()
    await w.find('button[aria-label="Filter"]').trigger('click')
    const pill = (text: string) => w.findAll('.pop .seg button').find(b => b.text() === text)
    await pill('Failures')?.trigger('click')
    expect(rows(w)).toEqual(['Picture One', 'GLM 5'])
    expect(w.find('.nbadge').text()).toBe('1')
    await pill('Venice')?.trigger('click')
    expect(rows(w)).toEqual(['GLM 5'])
    await w.find('.gclear').trigger('click')
    expect(rows(w)).toHaveLength(3)
    const model = w.find('.pop input[role="combobox"]')
    await model.trigger('focus')
    await model.setValue('picture')
    await model.trigger('keydown', { key: 'Enter' })
    expect(rows(w)).toEqual(['Picture One'])
    w.unmount()
  })

  it('opens one call at a time, readable, and finds text in it', async () => {
    const w = await page()
    const lines = w.findAll('.entry .row')
    await lines[0]?.trigger('click')
    expect(w.findAll('.detail')).toHaveLength(1)
    expect(w.find('.detail .msg .role').text()).toBe('Request')
    await lines[1]?.trigger('click')
    expect(w.findAll('.detail')).toHaveLength(1) // the first closed
    expect(w.findAll('.entry')[1]?.classes()).toContain('open')
    await w.find('.detail input[type="search"]').setValue('harbour')
    await flushPromises()
    expect(w.find('.detail .count').text()).toBe('none')
    await w.find('.detail input[type="search"]').setValue('Lighthouse')
    await flushPromises()
    expect(w.find('.detail .count').text()).toBe('1/1')
    expect(w.find('mark.hit.cur').text()).toBe('lighthouse')
    await w.findAll('.detail .seg button')[1]?.trigger('click')
    await flushPromises()
    expect(w.find('.detail pre').text()).toContain('"provider": "openrouter"')
    w.unmount()
  })
})
