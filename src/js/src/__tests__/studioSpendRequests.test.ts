import { describe, it, expect } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import StudioSpendRequests from '../components/studio/StudioSpendRequests.vue'
import { fakeServer } from './fakeServer'

const part = (over: object) => ({
  kind: 'chat',
  label: 'Chat model',
  model: 'venice/m',
  usd: 0.1,
  credits: 0,
  prompt_tokens: 8732,
  completion_tokens: 19832,
  reasoning_tokens: 19398,
  seconds: 129,
  tools: ['update_character'],
  complete: true,
  ...over,
})
const request = (over: object) => ({
  message_id: 1,
  conversation_id: 'c1',
  title: 'Silverstreak',
  at: '2026-11-29T10:00:00',
  prompt: 'rewrite her sheet',
  model: 'venice/m',
  status: 'done',
  total_usd: 0.125,
  usd: 0.125,
  credits: 0,
  incomplete: false,
  parts: [
    part({}),
    part({ kind: 'other', label: 'Other (title)', usd: 0.025, prompt_tokens: 0, completion_tokens: 0 }),
  ],
  ...over,
})

describe('StudioSpendRequests', () => {
  it('lists each request with its total, and its parts when clicked', async () => {
    const calls = fakeServer(() => ({ days: 30, requests: [request({})] }))
    const w = mount(StudioSpendRequests, { props: { days: 30 }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(calls[0]?.url).toBe('/api/chat/spend/requests?days=30')
    expect(w.find('.rq-row').text()).toContain('rewrite her sheet')
    expect(w.find('.rq-row').text()).toContain('$0.13')
    expect(w.find('.rq-parts').exists()).toBe(false)
    await w.find('.rq-row').trigger('click')
    const text = w.find('.rq-parts').text()
    expect(text).toContain('19,398 thinking')
    expect(text).toContain('called update_character')
    expect(text).toContain('Other (title)')
  })

  it('warns when a call never reported its cost', async () => {
    fakeServer(() => ({
      days: 30,
      requests: [request({ incomplete: true, parts: [part({ complete: false, usd: 0 })] })],
    }))
    const w = mount(StudioSpendRequests, { props: { days: 30 }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(w.find('.warn').exists()).toBe(true)
    await w.find('.rq-row').trigger('click')
    expect(w.find('.rq-parts').text()).toContain('unknown')
  })

  it('says so when nothing was spent', async () => {
    fakeServer(() => ({ days: 7, requests: [] }))
    const w = mount(StudioSpendRequests, { props: { days: 7 }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(w.text()).toContain('Nothing spent')
  })
})
