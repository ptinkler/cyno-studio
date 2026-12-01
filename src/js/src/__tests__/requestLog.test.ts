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
  request: { model: 'x' },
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
    await w.findAll('.seg button')[1]?.trigger('click')
    expect(rows(w)).toEqual(['Picture One', 'GLM 5'])
    expect(w.find('.nbadge').text()).toBe('1')
    await w.findAll('.pop select')[0]?.setValue('venice')
    expect(rows(w)).toEqual(['GLM 5'])
    await w.find('.gclear').trigger('click')
    expect(rows(w)).toHaveLength(3)
    await w.findAll('.pop select')[1]?.setValue('Picture One')
    expect(rows(w)).toEqual(['Picture One'])
    w.unmount()
  })

  it('opens a call on what was sent and what came back', async () => {
    const w = await page()
    expect(w.find('.detail').exists()).toBe(false)
    await w.find('.entry .row').trigger('click')
    expect(w.find('.detail').text()).toContain('"ok": true')
    w.unmount()
  })
})
