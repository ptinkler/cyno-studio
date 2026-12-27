import { ref } from 'vue'
import { fetchChatMessage } from './chatConversationsApi'
import type { GenerationItem } from './studioTypes'
import { messageOf } from '../utils/errors'

interface Exchange {
  request: unknown
  response: unknown
  error: string
}

const failed = (error: string): Exchange => ({ request: null, response: null, error })

// A card keeps every version it has had: the exchange is that of the one whose file this is
async function fromMessage(messageId: number, file: string | null | undefined): Promise<Exchange> {
  const { media } = await fetchChatMessage(messageId)
  const made = media.flatMap(card => [card, ...(card.versions ?? [])]).find(v => v.file === file)
  if (!made?.request) return failed('No request was kept for this one.')
  return { request: made.request, response: made.response ?? null, error: '' }
}

/** What an item sent its provider and what came back: its own copy, else read from its message. */
export function useItemRequest() {
  const exchange = ref<Exchange | null>(null)
  let asked = 0 // the viewer can move on before the answer is in

  async function view(item: GenerationItem): Promise<void> {
    const mine = ++asked
    let found: Exchange
    if (item.request || item.message_id === null) {
      found = { request: item.request, response: item.response, error: item.error ?? '' }
    } else {
      found = await fromMessage(item.message_id, item.file).catch((e: unknown) => failed(messageOf(e)))
    }
    if (mine === asked) exchange.value = found
  }
  function close(): void {
    asked++
    exchange.value = null
  }
  return { exchange, view, close }
}
