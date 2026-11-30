import { describe, it, expect } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import StudioSpendRequests from '../components/studio/StudioSpendRequests.vue'
import { fakeServer } from './fakeServer'

const ALL = ['pollo', 'venice', 'openrouter'] as const

const part = (over: object) => ({
  kind: 'chat',
  label: 'Chat model',
  model: 'venice/m',
  usd: 0.1,
  credits: 0,
  prompt_tokens: 8732,
  completion_tokens: 19832,
  reasoning_tokens: 19398,
  cached_tokens: 8000,
  cache_write_tokens: 0,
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
    const w = mount(StudioSpendRequests, { props: { days: 30, lit: ALL }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(calls[0]?.url).toBe('/api/chat/spend/requests?days=30&limit=100')
    expect(w.find('.rq-row').text()).toContain('rewrite her sheet')
    expect(w.find('.rq-row').text()).toContain('$0.13')
    expect(w.find('.rq-parts').exists()).toBe(false)
    await w.find('.rq-row').trigger('click')
    const text = w.find('.rq-parts').text()
    expect(text).toContain('19,398 thinking')
    expect(text).toContain('8,732 in (8,000 cached)')
    expect(text).toContain('called update_character')
    expect(text).toContain('Other (title)')
  })

  it('warns when a call never reported its cost', async () => {
    fakeServer(() => ({
      days: 30,
      requests: [request({ incomplete: true, parts: [part({ complete: false, usd: 0 })] })],
    }))
    const w = mount(StudioSpendRequests, { props: { days: 30, lit: ALL }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(w.find('.warn').exists()).toBe(true)
    await w.find('.rq-row').trigger('click')
    expect(w.find('.rq-parts').text()).toContain('unknown')
  })

  it('says so when nothing was spent', async () => {
    fakeServer(() => ({ days: 7, requests: [] }))
    const w = mount(StudioSpendRequests, { props: { days: 7, lit: ALL }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(w.text()).toContain('Nothing spent')
  })

  it('shows only the lit providers: their parts, and their share of the total', async () => {
    const video = part({ kind: 'media', label: 'Generated video', model: 'pollo/seedance25', usd: 0, credits: 10 })
    fakeServer(() => ({ days: 30, requests: [request({ parts: [part({ usd: 0.1 }), video] })] }))
    const w = mount(StudioSpendRequests, {
      props: { days: 30, lit: ['pollo'] },
      global: { stubs: { RouterLink: true } },
    })
    await flushPromises()
    expect(w.find('.rq-cost').text()).toBe('$0.60') // 10 credits, not the Venice chat call
    await w.find('.rq-row').trigger('click')
    expect(w.find('.rq-parts').text()).toContain('Generated video')
    expect(w.find('.rq-parts').text()).not.toContain('Chat model')
  })

  it('drops a request with nothing from a lit provider, and says so when none is lit', async () => {
    fakeServer(() => ({ days: 30, requests: [request({})] }))
    const w = mount(StudioSpendRequests, {
      props: { days: 30, lit: ['pollo'] },
      global: { stubs: { RouterLink: true } },
    })
    await flushPromises()
    expect(w.find('.rq-row').exists()).toBe(false)
    await w.setProps({ lit: [] })
    expect(w.text()).toContain('No provider is switched on')
  })

  it('fills each row by its cost relative to the dearest', async () => {
    fakeServer(() => ({
      days: 30,
      requests: [
        request({ message_id: 1, parts: [part({ usd: 0.4 })] }),
        request({ message_id: 2, parts: [part({ usd: 0.1 })] }),
      ],
    }))
    const w = mount(StudioSpendRequests, { props: { days: 30, lit: ALL }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    const fills = w.findAll('.rq-item').map(li => li.attributes('style'))
    expect(fills[0]).toContain('--fill: 100%')
    expect(fills[1]).toContain('--fill: 25%')
  })

  it('asks again when the period changes, and for more when the list is full', async () => {
    const full = Array.from({ length: 100 }, (_, i) => request({ message_id: i + 1, parts: [part({ usd: 0.01 })] }))
    const calls = fakeServer(() => ({ days: 30, requests: full }))
    const w = mount(StudioSpendRequests, { props: { days: 30, lit: ALL }, global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(w.find('.sum').text()).toContain('The newest 100 requests')
    await w.find('.more').trigger('click')
    await flushPromises()
    await w.setProps({ days: 7 })
    await flushPromises()
    expect(calls.map(c => c.url.split('?')[1])).toEqual(['days=30&limit=100', 'days=30&limit=200', 'days=7&limit=100'])
  })
})
