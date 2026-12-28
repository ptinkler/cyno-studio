import type { Question } from '../composables/chatConversationsApi'

/** A stretch of a reply's words, and the question it ends with (null for the words after the last one). */
export interface ReplyPart {
  words: string
  question: Question | null
}

/** A reply's words cut after each question it asks, so the answers can go in between. The last part has no question. */
export function replyParts(content: string, questions: readonly Question[] = []): [...ReplyPart[], ReplyPart] {
  const parts: ReplyPart[] = []
  let at = 0
  for (const question of questions) {
    const start = content.indexOf(question.question, at)
    if (start === -1) continue
    const end = start + question.question.length
    parts.push({ words: content.slice(at, end), question })
    at = end
  }
  return [...parts, { words: content.slice(at), question: null }]
}
