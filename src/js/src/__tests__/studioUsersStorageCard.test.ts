import { describe, it, expect } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import StudioUsersStorageCard from '../components/studio/StudioUsersStorageCard.vue'
import { fakeServer } from './fakeServer'

const GB = 1024 ** 3
const users = [
  { id: 'a', email: 'a@x.com', name: 'Ann', used_bytes: 3 * GB, quota_mb: 2048 },
  { id: 'b', email: 'b@x.com', name: null, used_bytes: 1024, quota_mb: null },
]

describe('StudioUsersStorageCard', () => {
  it("lists each user's use, marks one over the limit, and sets or clears a limit in GB", async () => {
    const calls = fakeServer(call => (call.method === 'GET' ? users : { quota_mb: null }))
    const w = mount(StudioUsersStorageCard)
    await flushPromises()
    const rows = w.findAll('.urow')
    expect(rows.map(r => r.find('.uname').text())).toEqual(['Ann', 'b@x.com'])
    expect(rows[0]?.find('.uused').classes()).toContain('over')
    expect((rows[0]?.find('input').element as HTMLInputElement).value).toBe('2')
    await rows[1]?.find('input').setValue('1.5')
    await rows[0]?.find('input').setValue('')
    await flushPromises()
    const puts = calls.filter(c => c.method === 'PUT').map(c => [c.url, c.body])
    expect(puts).toEqual([
      ['/api/admin/storage/users/b/quota', { quota_mb: 1536 }],
      ['/api/admin/storage/users/a/quota', { quota_mb: null }],
    ])
  })

  it('refuses a limit that is not a size above 0', async () => {
    const calls = fakeServer(call => (call.method === 'GET' ? users : {}))
    const w = mount(StudioUsersStorageCard)
    await flushPromises()
    await w.findAll('.urow')[1]?.find('input').setValue('0')
    await flushPromises()
    expect(calls.some(c => c.method === 'PUT')).toBe(false)
  })
})
