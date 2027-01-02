import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { VueWrapper } from '@vue/test-utils'
import ImportChatsModal from '../components/chat/ImportChatsModal.vue'
import { all, defined, one } from './dom'
import { fakeServer } from './fakeServer'

const thread = (id: string, kind: string) => ({ id, title: id, kind, space: null, updated_at: null })
const CHATS = [thread('story', 'chat'), thread('foxes', 'gallery'), thread('barns', 'gallery')]

describe('the Export tab', () => {
  let w: VueWrapper | undefined
  beforeEach(async () => {
    fakeServer(({ url }) =>
      url.endsWith('/export/chats') ? { chats: CHATS } : { folder: '', files: [], job: { state: 'idle' } },
    )
    const mounted = mount(ImportChatsModal, { props: { visible: false }, attachTo: document.body })
    w = mounted
    await mounted.setProps({ visible: true })
    await flushPromises()
    await press('Export')
  })
  afterEach(() => {
    w?.unmount()
  })

  async function press(label: string): Promise<void> {
    defined(
      all('.dialog button').find(b => b.textContent.trim() === label),
      label,
    ).click()
    await flushPromises()
  }
  async function tickAll(): Promise<void> {
    one('.file-item.all input').click()
    await flushPromises()
  }
  const names = (): string[] => all('.file-name').map(n => n.textContent)
  const link = (): HTMLAnchorElement => one(HTMLAnchorElement, 'a[download]')

  it('downloads only the galleries when showing galleries', async () => {
    await press('Galleries')
    expect(names()).toEqual(['foxes', 'barns'])
    await tickAll()
    expect(link().textContent).toBe('Download 2 galleries')
    expect(link().getAttribute('href')).toBe('/api/chat/export?ids=foxes%2Cbarns')
  })

  it('forgets what was ticked when the kind changes, so a hidden chat is never downloaded', async () => {
    await tickAll()
    await press('Galleries')
    expect(all('a[download]')).toHaveLength(0)
    await press('Chats')
    expect(names()).toEqual(['story'])
  })

  it('asks for everything without listing every id', async () => {
    await tickAll()
    expect(link().textContent).toBe('Download 3 threads')
    expect(link().getAttribute('href')).toBe('/api/chat/export')
  })
})
