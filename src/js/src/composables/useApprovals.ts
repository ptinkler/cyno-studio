import type { TurnEventOf } from './chatStreamApi'
import { answerApproval } from './useChat'
import { confirmDialog, dialog, settleDialog } from './useDialog'
import type { ShowToast } from './useToast'
import { messageOf } from '../utils/errors'

type ApprovalEvent = TurnEventOf<'approval'>

let showing: string | null = null // the question the dialog is on

// Ask the user, with the dialog; false for a no, or when the question was taken down meanwhile
async function ask(event: ApprovalEvent): Promise<boolean> {
  showing = event.id
  const remove = event.action === 'delete'
  const ok = await confirmDialog({
    title: `${remove ? 'Delete' : 'Change'} saved ${event.kind}?`,
    message: `The chat model wants to ${event.action} the saved ${event.kind} “${event.name}”, for every chat that uses it.\n\n${event.summary}`,
    confirmLabel: remove ? 'Delete' : 'Approve',
    danger: remove,
  })
  if (showing === event.id) showing = null
  return !!ok
}

// The chat model asked to change or delete a saved character or instruction: ask the user, and tell the
// waiting reply their answer. `expired` (no answer in time, or the reply was stopped) takes the question down.
export async function onApprovalEvent(convId: string, event: ApprovalEvent, showToast: ShowToast): Promise<void> {
  if (event.status === 'expired') {
    if (showing === event.id && dialog.open) settleDialog(null)
    return
  }
  const approve = await ask(event)
  try {
    const { answered } = await answerApproval(convId, event.id, approve)
    if (!answered && approve) showToast('That request had already expired, so nothing was changed', 'info')
  } catch (e) {
    showToast(`Couldn't send your answer: ${messageOf(e)}`, 'error')
  }
}
