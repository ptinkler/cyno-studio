import { describe, it, expect } from 'vitest'
import { imageLabel, requestView } from '../utils/requestView'

const chat = {
  model: 'glm-5',
  messages: [
    { role: 'system', content: 'Be brief.\n\nToday is Tuesday.' },
    {
      role: 'user',
      content: [
        { type: 'text', text: 'a fox' },
        { type: 'image_url', image_url: { url: 'data:image/jpeg;base64,… (357 KB)' } },
      ],
    },
    {
      role: 'assistant',
      content: null,
      tool_calls: [
        {
          id: 'c1',
          type: 'function',
          function: { name: 'generate_image', arguments: '{"prompt": "A red fox", "n": 1}' },
        },
      ],
    },
    { role: 'tool', tool_call_id: 'c1', content: '{"ok": true, "result": "Image generated"}' },
  ],
  stream: true,
  venice_parameters: { include_venice_system_prompt: false },
}
const reply = {
  content: 'Here it is.',
  tool_calls: null,
  finish_reason: 'stop',
  usage: { prompt_tokens: 3125, completion_tokens: 17 },
}

describe('requestView', () => {
  it('lays a chat out message by message, with pictures as labels and tool calls unpacked', () => {
    const view = requestView(chat, reply)
    expect(view.messages.map(m => m.role)).toEqual(['system', 'user', 'assistant', 'tool'])
    expect(view.messages[0]?.parts).toEqual([{ kind: 'text', text: 'Be brief.\n\nToday is Tuesday.' }])
    expect(view.messages[1]?.parts).toEqual([
      { kind: 'text', text: 'a fox' },
      { kind: 'image', label: 'jpeg · 357 KB' },
    ])
    expect(view.messages[2]?.parts).toEqual([
      {
        kind: 'tool',
        name: 'generate_image',
        fields: [
          ['prompt', 'A red fox'],
          ['n', '1'],
        ],
      },
    ])
    expect(view.messages[3]?.parts).toEqual([
      {
        kind: 'fields',
        fields: [
          ['ok', 'true'],
          ['result', 'Image generated'],
        ],
      },
    ])
  })

  it('keeps the other settings, and sums up the reply', () => {
    const view = requestView(chat, reply)
    expect(view.settings).toEqual([
      ['model', 'glm-5'],
      ['stream', 'true'],
      ['venice_parameters', '{"include_venice_system_prompt":false}'],
    ])
    expect(view.response).toEqual([{ kind: 'text', text: 'Here it is.' }])
    expect(view.stats).toEqual(['stop', '3125 tokens in', '17 out'])
  })

  it('shows a request that is not a chat as its fields, and a text response as text', () => {
    const view = requestView({ model: 'flux', prompt: 'a barn', width: 1024 }, 'queued')
    expect(view.messages).toEqual([])
    expect(view.settings).toEqual([
      ['model', 'flux'],
      ['prompt', 'a barn'],
      ['width', '1024'],
    ])
    expect(view.response).toEqual([{ kind: 'text', text: 'queued' }])
  })

  it('keeps tool arguments that are not JSON as they are', () => {
    const call = { role: 'assistant', tool_calls: [{ function: { name: 'x', arguments: 'not json' } }] }
    expect(requestView({ messages: [call] }, null).messages[0]?.parts).toEqual([
      { kind: 'tool', name: 'x', fields: [['arguments', 'not json']] },
    ])
  })

  it('labels only shortened inline pictures', () => {
    expect(imageLabel('data:image/png;base64,… (2420 KB)')).toBe('png · 2420 KB')
    expect(imageLabel('https://example.com/a.png')).toBeNull()
  })
})
