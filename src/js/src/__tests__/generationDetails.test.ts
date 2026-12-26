import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import GenerationDetails from '../components/studio/GenerationDetails.vue'
import type { GenerationItem } from '../composables/studioTypes'

const item = (given: Partial<GenerationItem> = {}): GenerationItem => ({
  id: 'm1',
  kind: 'image',
  conversation_id: 'c1',
  message_id: 1,
  prompt: 'a fox in snow',
  model: 'venice/chroma',
  params: { aspect_ratio: '1:1', resolution: '1K', refs: ['up_a.png', 'char:3/img_b.png'] },
  created_at: new Date(Date.now() - 5 * 60_000).toISOString(),
  conversation_title: 'Fox chat',
  ...given,
})

const show = (given: Partial<GenerationItem> = {}, size: { width: number; height: number } | null = null) =>
  mount(GenerationDetails, { props: { item: item(given), cost: '$0.01', size } })

describe('GenerationDetails', () => {
  it('shows the facts, the settings and the pictures it was made from', () => {
    const w = show({}, { width: 1024, height: 768 })
    const facts = w.findAll('.gd-facts').map(f => f.text())
    expect(facts[0]).toContain('Venice')
    expect(facts[0]).toContain('$0.01')
    expect(facts[0]).toContain('5 min ago')
    expect(facts[1]).toBe('1024 × 768 · 4:3 landscape')
    expect(w.find('.gd-specs').text()).toBe('1K · 1:1')
    expect(w.findAll('.gd-thumbs img').map(i => i.attributes('src'))).toEqual([
      '/api/chat/media/c1/up_a.png',
      '/api/characters/3/images/img_b.png',
    ])
  })

  it('names every chat it is in, each opening that chat', async () => {
    const w = show({
      chats: [
        { id: 'c1', title: 'Fox chat' },
        { id: 'c2', title: 'Fox branch' },
      ],
    })
    const links = w.findAll('.gd-chat')
    expect(links.map(l => l.text())).toEqual(['Fox chat', 'Fox branch'])
    await links[1]?.trigger('click')
    expect(w.emitted('open-thread')).toEqual([['c2']])
  })

  it('leaves out what it has nothing for', () => {
    const w = show({ params: null, model: null, chats: [], conversation_id: '' })
    expect(w.find('.gd-specs').exists()).toBe(false)
    expect(w.find('.gd-thumbs').exists()).toBe(false)
    expect(w.find('.gd-chats').exists()).toBe(false)
  })
})
