import type { components } from '../api/schema'
import { api } from './useApi'

// Composer helpers: price a generation, rewrite a prompt, list voices, stop a running reply.
type Schemas = components['schemas']

export type Voice = Schemas['Voice']

// Pollo's credit estimate for a generation ({ estimate: { credits, full_credits } | null })
export const estimateChatCost = (data: Schemas['EstimateRequest']) => api.post('/api/chat/estimate', data)
export const enhanceChatPrompt = (data: Schemas['EnhancePrompt']) => api.post('/api/chat/enhance-prompt', data)
// Pollo's official TTS voices: { voices: [{ voiceId, voiceName, language, gender, ... }], total }
export const fetchAudioVoices = (pageSize = 50) => api.get(`/api/chat/audio/voices?page_size=${String(pageSize)}`)
// The user's answer to a change the chat model asked to make to a saved character or instruction;
// `answered` is false when the question had already gone (timed out, or the reply was stopped)
export const answerApproval = (conversationId: string, approvalId: string, approve: boolean) =>
  api.post(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/approvals/${encodeURIComponent(approvalId)}`,
    {
      approve,
    },
  )
// Stop a running reply; `cancelled` says whether it was still running
export const cancelChatMessage = (messageId: number) => api.post(`/api/chat/messages/${String(messageId)}/cancel`)
