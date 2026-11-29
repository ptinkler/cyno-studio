import { describe, it, expect } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import StudioUsage from '../components/studio/StudioUsage.vue'
import { fakeServer } from './fakeServer'

const row = (model: string, kind: string, usd: number) => ({ model, kind, usd, credits: 0, count: 1 })

describe('Credit usage provider switches', () => {
  it('a dimmed provider card drops its models out of the breakdown and the total', async () => {
    fakeServer(call =>
      call.url.includes('/spend/breakdown')
        ? {
            days: 30,
            total_usd: 3,
            rows: [row('venice/chat-a', 'chat', 2), row('pollo/vid-b', 'video', 1)],
          }
        : { keys: {} },
    )
    const w = mount(StudioUsage, { global: { stubs: { RouterLink: true } } })
    await flushPromises()
    expect(w.findAll('.bd-table tbody tr')).toHaveLength(2)
    const venice = w.findAll('.pcard')[2]
    expect(venice?.attributes('aria-checked')).toBe('true')
    await venice?.trigger('click')
    expect(venice?.attributes('aria-checked')).toBe('false')
    expect(w.findAll('.bd-table tbody tr')).toHaveLength(1)
    expect(w.find('.bd-table tfoot').text()).toContain('$1.00')
    await venice?.trigger('click')
    expect(w.findAll('.bd-table tbody tr')).toHaveLength(2)
  })
})
