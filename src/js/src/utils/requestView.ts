// A logged provider call made readable: a chat's messages one by one, tool calls with their arguments unpacked,
// pictures as a short label, and every other value as `key: value`, instead of nested JSON with escaped strings
import { asRecord } from './storage'

/** A name and what it was set to, as text. */
export type Field = readonly [key: string, value: string]

export type Part =
  | { kind: 'text'; text: string }
  | { kind: 'image'; label: string }
  | { kind: 'tool'; name: string; fields: Field[] }
  | { kind: 'fields'; fields: Field[] }

/** One message of a chat: who it is from, and what's in it. */
export interface Message {
  role: string
  parts: Part[]
}

export interface RequestView {
  /** The chat's messages, when the call was a chat; otherwise empty, and everything sent is in `settings`. */
  messages: Message[]
  /** Everything else that was sent. */
  settings: Field[]
  /** What came back: the reply's text, tool calls and anything else (a string reply is one text part). */
  response: Part[]
  /** The response's small facts: how it finished and the tokens it used. */
  stats: string[]
}

// The log shortens inline pictures to "data:image/jpeg;base64,… (357 KB)"
const DATA_URL = /^data:(\w+)\/([\w.+-]+);base64,…\s*\(([^)]+)\)$/

/** A value as text: strings as they are, pictures as a label, anything else as compact JSON. */
export function show(value: unknown): string {
  if (typeof value === 'string') return imageLabel(value) ?? value
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

/** "jpeg · 357 KB" for a shortened inline picture, otherwise null. */
export function imageLabel(text: string): string | null {
  const m = DATA_URL.exec(text)
  return m ? `${m[2] ?? ''} · ${m[3] ?? ''}` : null
}

export const fieldsOf = (value: unknown): Field[] => Object.entries(asRecord(value)).map(([k, v]) => [k, show(v)])

// A JSON string (tool arguments, a tool's result) opened up, or the text itself when it isn't JSON
function parsed(text: string): unknown {
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

function contentParts(content: unknown, role: string): Part[] {
  if (typeof content === 'string') {
    const value = role === 'tool' ? parsed(content) : content
    return typeof value === 'object' && value !== null
      ? [{ kind: 'fields', fields: fieldsOf(value) }]
      : [textPart(content)]
  }
  if (!Array.isArray(content)) return []
  return content.flatMap((item): Part[] => {
    const piece = asRecord(item)
    if (piece['type'] === 'text' && typeof piece['text'] === 'string') return [textPart(piece['text'])]
    if (piece['type'] === 'image_url') return [{ kind: 'image', label: show(asRecord(piece['image_url'])['url']) }]
    return [{ kind: 'fields', fields: fieldsOf(piece) }]
  })
}

const textPart = (text: string): Part => {
  const label = imageLabel(text)
  return label ? { kind: 'image', label } : { kind: 'text', text }
}

function toolParts(calls: unknown): Part[] {
  if (!Array.isArray(calls)) return []
  return calls.map(call => {
    const fn = asRecord(asRecord(call)['function'])
    const args = typeof fn['arguments'] === 'string' ? parsed(fn['arguments']) : fn['arguments']
    const fields = typeof args === 'object' && args !== null ? fieldsOf(args) : [['arguments', show(args)] as const]
    return { kind: 'tool', name: show(fn['name']), fields }
  })
}

function message(raw: unknown): Message {
  const m = asRecord(raw)
  const role = typeof m['role'] === 'string' ? m['role'] : 'message'
  return { role, parts: [...contentParts(m['content'], role), ...toolParts(m['tool_calls'])] }
}

function responseParts(response: unknown): Part[] {
  if (typeof response === 'string') return response ? [{ kind: 'text', text: response }] : []
  const r = asRecord(response)
  const parts: Part[] = []
  if (typeof r['content'] === 'string' && r['content']) parts.push({ kind: 'text', text: r['content'] })
  parts.push(...toolParts(r['tool_calls']))
  const rest = Object.entries(r).filter(([k]) => !['content', 'tool_calls', 'finish_reason', 'usage'].includes(k))
  if (rest.length) parts.push({ kind: 'fields', fields: rest.map(([k, v]) => [k, show(v)]) })
  return parts
}

function stats(response: unknown): string[] {
  const r = asRecord(response)
  const usage = asRecord(r['usage'])
  const out: string[] = []
  if (typeof r['finish_reason'] === 'string') out.push(r['finish_reason'])
  if (typeof usage['prompt_tokens'] === 'number') out.push(`${String(usage['prompt_tokens'])} tokens in`)
  if (typeof usage['completion_tokens'] === 'number') out.push(`${String(usage['completion_tokens'])} out`)
  return out
}

export function requestView(request: unknown, response: unknown): RequestView {
  const sent = asRecord(request)
  const isChat = Array.isArray(sent['messages'])
  return {
    messages: isChat ? (sent['messages'] as unknown[]).map(message) : [],
    settings: Object.entries(sent)
      .filter(([k]) => !(isChat && k === 'messages'))
      .map(([k, v]) => [k, show(v)]),
    response: responseParts(response),
    stats: stats(response),
  }
}
