import { reactive } from 'vue'
import type { ComputedRef, Ref } from 'vue'
import type { TurnEvent, TurnEventOf } from './chatStreamApi'
import type { StudioState, UiMessage } from './studioTypes'
import type { TurnSettingsBody } from './useComposerSettings'
import { deleteChatBelow, fetchBelowInfo } from './chatConversationsApi'
import { answerQuestion, sendChatMessage, retryChatMessage, editChatMessage } from './chatStreamApi'
import { cancelChatMessage } from './chatToolsApi'
import { confirmDialog } from './useDialog'
import { belowDialogOptions } from './studioDelete'
import { upsert } from './useChatCharacters'
import type { Attachment } from './useChatAttachments'
import type { ShowToast } from './useToast'
import { messageOf } from '../utils/errors'
import { attType } from '../utils/refItems'

/** Starts one kind of turn (send, retry, edit, reword) and feeds its events to `onEvent`. */
export type TurnStarter<B> = (
  convId: string,
  body: B,
  onEvent: (event: TurnEvent) => void,
  signal?: AbortSignal,
) => Promise<void>

interface TurnHooks {
  state: StudioState & {
    streamingId: Ref<number | string | null>
    draft: Ref<string>
    lane: Ref<'gallery' | null>
    sendingIds: Ref<Set<string | null>>
    canSend: ComputedRef<boolean>
  }
  /** The draft's side: attachments, limits and the settings to send. */
  composer: {
    attachments: Ref<Attachment[]>
    unusedAttachments: ComputedRef<Set<string>>
    imageLimit: () => number
    clearAttachments: () => void
    /** Copy files attached in another chat into this one. */
    bringTo: (id: string, wanted: readonly Attachment[]) => Promise<void>
    turnSettings: () => TurnSettingsBody
    /** The draft in the words that are sent (characters by name), for the attachments going with it. */
    written: (text: string, sent: readonly Attachment[]) => string
  }
  thread: {
    openThread: (id: string) => Promise<boolean>
    ensureThread: () => Promise<string>
    messageIndex: (id: number | string | null | undefined) => number
  }
  polling: { ensure: () => void }
  refreshAfterBilling: () => void
  showToast: ShowToast
}

const isSent = (a: Attachment): a is Attachment & { file: string } => a.file !== null

// Sending and the streamed turn that follows (the same protocol as ChatView): send / retry / edit / stop.
// `state` is the Studio's shared refs; `composer` is the draft's side (attachments, limits, settings to send);
// `thread` and `used` are the pieces a turn calls back into.
export function useStudioTurns({ state, composer, thread, polling, refreshAfterBilling, showToast }: TurnHooks) {
  const { threads, active, activeThread, messages, streamingId, draft, lane, sending, sendingIds, canSend } = state
  const { attachments, unusedAttachments, imageLimit, clearAttachments, bringTo, turnSettings, written } = composer
  const { openThread, ensureThread, messageIndex } = thread
  const aborts = new Map<string, AbortController>() // thread id -> AbortController of its live turn

  // --- What each streamed event does to the shown chat -----------------------------------------------------------

  function onStart(event: TurnEventOf<'start'>, tempUser: UiMessage | null): void {
    if (event.user_message) {
      const i = tempUser ? messages.value.indexOf(tempUser) : messageIndex(event.user_message.id)
      if (i !== -1) messages.value.splice(i, 1, event.user_message)
    }
    // A reply being written again is already in the list: replace it rather
    // than pushing a duplicate (its content comes back blank, ready for deltas).
    const reply = event.assistant_message
    const at = messageIndex(reply.id)
    if (at === -1) messages.value.push(reply)
    else messages.value.splice(at, 1, reply)
    if (!reply.lane) streamingId.value = reply.id
  }

  function onDelta(event: TurnEventOf<'delta'>): void {
    const message = messages.value[messageIndex(streamingId.value)]
    if (message) message.content += event.text
  }

  function onMedia(event: TurnEventOf<'media'>): void {
    const message = messages.value[messageIndex(event.message_id)]
    if (!message) return
    const previous = message.media.find(x => x.id === event.item.id)
    upsert(message.media, event.item)
    // Flipped pending → done: announce it (the gallery queue has no toast of its own).
    if (event.item.status === 'done' && (!previous || previous.status === 'pending')) {
      showToast(`${event.item.kind === 'video' ? 'Video' : 'Image'} ready`, 'success')
      refreshAfterBilling()
    }
  }

  function onTitle(event: TurnEventOf<'title'>): void {
    if (activeThread.value) activeThread.value.title = event.title
    const t = threads.value.find(x => x.id === active.value)
    if (t) t.title = event.title
  }

  function onDone(event: TurnEventOf<'done'>): void {
    if (!event.message) return
    const i = messageIndex(event.message.id)
    if (i !== -1) messages.value.splice(i, 1, event.message)
  }

  function handle(event: TurnEvent, tempUser: UiMessage | null): void {
    switch (event.type) {
      case 'start':
        onStart(event, tempUser)
        break
      case 'delta':
        onDelta(event)
        break
      case 'media':
        onMedia(event)
        break
      case 'title':
        onTitle(event)
        break
      case 'done':
        onDone(event)
        break
      default:
        break // an `error` ends with a `done` that carries the message
    }
  }

  // --- Running a turn --------------------------------------------------------------------------------------------

  const setSending = (id: string, on: boolean): void => {
    const next = new Set(sendingIds.value)
    if (on) next.add(id)
    else next.delete(id)
    sendingIds.value = next
  }

  // A turn that failed before it started: say so, and put the thread back as it was
  function onTurnFailed(e: unknown, id: string, body: object, tempUser: UiMessage | null, giveBack?: () => void): void {
    giveBack?.()
    showToast(messageOf(e), 'error')
    if (active.value !== id) return
    if ('message_id' in body) void openThread(id)
    else if (tempUser) messages.value = messages.value.filter(m => m !== tempUser)
  }

  /** `giveBack` puts what the user wrote back in the composer when the turn never started. */
  async function runTurn<B extends object>(
    start: TurnStarter<B>,
    id: string,
    body: B,
    tempUser: UiMessage | null,
    giveBack?: () => void,
  ): Promise<void> {
    const gallery = 'lane' in body && body.lane === 'gallery' // runs in the background: no busy thread, no streamed text
    const controller = new AbortController()
    if (!gallery) {
      setSending(id, true)
      aborts.set(id, controller)
    }
    const progress = { started: false } // set from the stream's callback
    try {
      await start(id, body, eventHandler(id, gallery, tempUser, progress), controller.signal)
    } catch (e) {
      if (!isAbort(e) && !progress.started) onTurnFailed(e, id, body, tempUser, giveBack)
    } finally {
      if (!gallery) settleTurn(id)
      polling.ensure()
      refreshAfterBilling()
    }
  }

  // Once the user opens another thread the stream must not touch the shown messages; the server keeps
  // going and polling picks the result up.
  const eventHandler =
    (id: string, gallery: boolean, tempUser: UiMessage | null, progress: { started: boolean }) =>
    (event: TurnEvent): void => {
      progress.started ||= event.type === 'start'
      if (active.value === id && !(gallery && event.type === 'delta')) handle(event, tempUser)
    }

  const isAbort = (e: unknown): boolean => e instanceof Error && e.name === 'AbortError'

  function settleTurn(id: string): void {
    setSending(id, false)
    aborts.delete(id)
    if (active.value === id) streamingId.value = null
  }

  // --- Send / retry / edit / stop --------------------------------------------------------------------------------

  // The user's prompt as it shows while the turn starts: replaced by the server's copy on the `start` event.
  function localPrompt(
    id: string,
    content: string,
    sent: readonly (Attachment & { file: string })[],
    mode: string,
  ): UiMessage {
    return reactive<UiMessage>({
      id: `tmp-${String(Date.now())}`,
      conversation_id: id,
      parent_id: null,
      role: 'user',
      content,
      media: sent.map(a => ({ id: a.key, kind: attType(a), source: 'upload', status: 'done', file: a.file })),
      model: null,
      mode,
      lane: lane.value,
      status: 'done',
      error: null,
      cost: null,
      has_request: false,
      text_versions: 0,
      text_shown: 0,
      text_cost: null,
      created_at: null,
      siblings: [],
    })
  }

  // What was written goes back in the box, above anything written since
  function returnDraft(text: string): void {
    draft.value = [text, draft.value].filter(t => t.trim()).join('\n\n')
  }

  function returnAttachments(sent: readonly Attachment[]): void {
    const back = sent.filter(a => !attachments.value.some(other => other.file === a.file))
    attachments.value = [...back, ...attachments.value]
  }

  async function sendNow(): Promise<void> {
    const going = (): (Attachment & { file: string })[] =>
      attachments.value.filter(isSent).filter(a => !unusedAttachments.value.has(a.key))
    let sent = going()
    const images = sent.filter(a => !a.video && !a.audio).length
    if (images > imageLimit()) {
      showToast(
        `This video model takes ${String(imageLimit())} image${imageLimit() === 1 ? '' : 's'} — remove some, or pick a reference-image model (e.g. a “Ref” model)`,
        'error',
      )
      return
    }
    const id = await ensureThread()
    await bringTo(id, sent)
    sent = going()
    const text = draft.value
    const content = written(text.trim(), sent)
    const settings = turnSettings()
    const tempUser = localPrompt(id, content, sent, settings.mode)
    messages.value.push(tempUser)
    draft.value = ''
    clearAttachments()
    // Not awaited: runTurn marks a chat thread as sending before its first await, which blocks a second send;
    // a gallery send never blocks, so it can go again at once.
    const body = { ...settings, content, attachments: sent.map(a => a.file), lane: lane.value }
    void runTurn(sendChatMessage, id, body, tempUser, () => {
      returnDraft(text)
      returnAttachments(sent)
    })
  }

  // Set from the moment Send is pressed until the turn is under way. `sending`
  // only switches on inside runTurn, after ensureThread() (a network call for a
  // new thread) — without this a second Enter/click in that gap passed
  // canSend and sent, and paid for, the prompt twice.
  let submitting = false
  async function send(): Promise<void> {
    if (!canSend.value || submitting) return
    submitting = true
    try {
      await sendNow()
    } catch (e) {
      showToast(messageOf(e), 'error') // nothing was sent: the draft is still in the box
    } finally {
      submitting = false
    }
  }

  // A response redone with messages under it: asked first, then they are deleted (a gallery send stands alone,
  // so nothing is under it). False: the user said no, or the delete failed, and nothing is redone.
  const savedId = (msg: UiMessage | undefined): number | null => (typeof msg?.id === 'number' ? msg.id : null)
  const hasBelow = (reply: UiMessage): boolean =>
    !reply.lane && messages.value.slice(messageIndex(reply.id) + 1).some(m => !m.lane)
  async function clearBelow(reply: UiMessage): Promise<boolean> {
    const id = savedId(reply)
    if (id === null || !hasBelow(reply)) return true
    try {
      const info = await fetchBelowInfo(id)
      if (!info.messages) return true
      const result = await confirmDialog(belowDialogOptions(info))
      if (!result) return false
      const shown = await deleteChatBelow(id, { deleteMedia: result.checked })
      activeThread.value = shown.conversation
      messages.value = [...shown.messages]
      return true
    } catch (e) {
      showToast(messageOf(e), 'error')
      return false
    }
  }

  async function retry(msg: UiMessage): Promise<void> {
    const i = messageIndex(msg.id)
    if (sending.value || i === -1 || !active.value || typeof msg.id !== 'number') return
    if (!(await clearBelow(msg))) return
    // Redone in place: the response keeps its place (its words and media get new versions)
    const body = { ...turnSettings(), message_id: msg.id }
    await runTurn(retryChatMessage, active.value, body, null)
  }

  // The response a prompt has (what is under it is under its response), else the prompt itself
  function responseTo(prompt: UiMessage): UiMessage {
    const next = messages.value[messageIndex(prompt.id) + 1]
    return next?.role === 'assistant' ? next : prompt
  }

  async function editMessage(msg: UiMessage, content: string): Promise<void> {
    const i = messageIndex(msg.id)
    if (sending.value || i === -1 || !active.value || typeof msg.id !== 'number') return
    if (!(await clearBelow(responseTo(msg)))) return
    const giveBack = showEdit(msg, content)
    const body = { ...turnSettings(), message_id: msg.id, content }
    await runTurn(editChatMessage, active.value, body, null, giveBack)
  }

  // Changed in place: the prompt keeps its place; its response is redone as new versions. Returns what puts a new
  // wording in the message box if it couldn't be saved.
  function showEdit(msg: UiMessage, content: string): () => void {
    const shown = messages.value[messageIndex(msg.id)]
    const before = shown?.content
    if (shown) shown.content = content
    return () => {
      if (content !== before) returnDraft(content)
    }
  }

  const resendMessage = (msg: UiMessage): Promise<void> => editMessage(msg, msg.content)

  // The answer to the question a reply stopped at: the same reply carries on (the draft stays as it is)
  async function answer(msg: UiMessage, text: string): Promise<void> {
    if (sending.value || !active.value || typeof msg.id !== 'number') return
    const body = { ...turnSettings(), message_id: msg.id, answer: text }
    await runTurn(answerQuestion, active.value, body, null)
  }

  async function stop(): Promise<void> {
    const id = streamingId.value
    if (typeof id !== 'number') return
    try {
      await cancelChatMessage(id)
    } catch {
      if (active.value) aborts.get(active.value)?.abort()
    }
  }

  return { runTurn, send, retry, editMessage, resendMessage, answer, stop }
}
