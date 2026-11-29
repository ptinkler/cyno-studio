import { describe, it, expect, beforeEach, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import type { TurnEventOf } from '../composables/chatStreamApi'
import { onApprovalEvent } from '../composables/useApprovals'
import * as dialogs from '../composables/useDialog'
import { fakeServer } from './fakeServer'
import type { Call } from './fakeServer'

// The confirm dialog is answered by an app-level host, so it is a spy here
vi.mock('../composables/useDialog', async importOriginal => ({
  ...(await importOriginal<typeof dialogs>()),
  confirmDialog: vi.fn(),
}))
const confirmDialog = vi.mocked(dialogs.confirmDialog)

const asked: TurnEventOf<'approval'> = {
  type: 'approval',
  id: 'abc',
  status: 'pending',
  action: 'update',
  kind: 'instruction',
  name: 'Rules',
  summary: 'new text: Be brief.',
}

let calls: Call[]
const showToast = vi.fn()
let answered = true
beforeEach(() => {
  vi.clearAllMocks()
  answered = true
  calls = fakeServer(() => ({ answered }))
})

describe('the chat model asking to change a saved item', () => {
  it('shows what it wants and sends the approval', async () => {
    confirmDialog.mockResolvedValue({ checked: false })
    await onApprovalEvent('c1', asked, showToast)
    expect(confirmDialog).toHaveBeenCalledWith(
      expect.objectContaining({ title: 'Change saved instruction?', confirmLabel: 'Approve', danger: false }),
    )
    expect(String(confirmDialog.mock.calls[0]?.[0].message)).toContain('new text: Be brief.')
    expect(calls.map(c => [c.method, c.url, c.body])).toEqual([
      ['POST', '/api/chat/conversations/c1/approvals/abc', { approve: true }],
    ])
  })

  it('sends a no, and marks a delete as dangerous', async () => {
    confirmDialog.mockResolvedValue(false)
    await onApprovalEvent('c1', { ...asked, action: 'delete', kind: 'character' }, showToast)
    expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ confirmLabel: 'Delete', danger: true }))
    expect(calls[0]?.body).toEqual({ approve: false })
  })

  it('says so when an approval arrives after the question expired', async () => {
    confirmDialog.mockResolvedValue({ checked: false })
    answered = false
    await onApprovalEvent('c1', asked, showToast)
    await flushPromises()
    expect(showToast).toHaveBeenCalledWith(expect.stringContaining('expired'), 'info')
  })

  it('takes the dialog down when the question expires', async () => {
    let settle: (value: false) => void = () => undefined
    confirmDialog.mockImplementation(
      () =>
        new Promise<false>(resolve => {
          settle = resolve
        }),
    )
    dialogs.dialog.open = true
    const waiting = onApprovalEvent('c1', asked, showToast)
    await onApprovalEvent('c1', { ...asked, status: 'expired' }, showToast)
    expect(dialogs.dialog.open).toBe(false)
    settle(false)
    await waiting
  })
})
