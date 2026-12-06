import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import ChatMessage from '../components/chat/ChatMessage.vue'
import { mediaCard, uiMessage } from './models'

const transcript = mediaCard({
  id: 't1',
  kind: 'transcript',
  file: 'stt_a.srt',
  prompt: '',
  model: 'pollo/speech2text',
  text: 'Hello there.',
})

const show = (item = transcript) =>
  mount(ChatMessage, {
    props: {
      convId: 'c1',
      message: uiMessage({ id: 3, role: 'assistant', content: '', status: 'done', media: [item] }),
    },
  })

describe('a speech-to-text card', () => {
  it('shows the words, copies them, and downloads the .srt', () => {
    const w = show()
    expect(w.find('.transcript').text()).toBe('Hello there.')
    expect(w.find('button[aria-label="Copy the text"]').exists()).toBe(true)
    const download = w.find('a[aria-label="Download"]')
    expect(download.attributes('download')).toBe('stt_a.srt')
    expect(download.attributes('data-tip')).toBe('Download subtitles (.srt)')
    expect(w.find('audio').exists()).toBe(false)
  })

  it('says so when there were no words, with nothing to copy', () => {
    const w = show({ ...transcript, text: '' })
    expect(w.find('.transcript').text()).toBe('No words in the transcript')
    expect(w.find('button[aria-label="Copy the text"]').exists()).toBe(false)
  })
})
