import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import DropZone from '../components/DropZone.vue'

const png = (name = 'a.png'): File => new File(['x'], name, { type: 'image/png' })
const zip = (): File => new File(['x'], 'e.zip', { type: 'application/zip' })

function paste(files: File[]): ClipboardEvent {
  const event = new Event('paste', { cancelable: true }) as ClipboardEvent
  Object.defineProperty(event, 'clipboardData', { value: { files } })
  window.dispatchEvent(event)
  return event
}

describe('DropZone', () => {
  it('passes on only the files it accepts, dropped or chosen', async () => {
    const w = mount(DropZone, { props: { accept: 'image/png,image/jpeg' } })
    const drop = new Event('drop', { cancelable: true })
    Object.defineProperty(drop, 'dataTransfer', { value: { files: [png(), zip()] } })
    w.find('.dropzone').element.dispatchEvent(drop)
    const input = w.find('input[type=file]').element
    Object.defineProperty(input, 'files', { value: [png('b.png')] })
    await w.find('input[type=file]').trigger('change')
    const sent = w.emitted<[File[]]>('files') ?? []
    expect(sent.map(([files]) => files.map(f => f.name))).toEqual([['a.png'], ['b.png']])
    w.unmount()
  })

  it('opens the file chooser on a click or Enter', async () => {
    const w = mount(DropZone, {
      props: { accept: 'image/*' },
      attachTo: document.body,
    })
    const input = w.find('input[type=file]').element
    let opened = 0
    input.addEventListener('click', () => (opened += 1))
    await w.find('.dropzone').trigger('click')
    await w.find('.dropzone').trigger('keydown', { key: 'Enter' })
    expect(opened).toBe(2)
    w.unmount()
  })

  it('lights up while files are over it', async () => {
    const w = mount(DropZone, { props: { accept: 'image/*' } })
    await w.trigger('dragover')
    expect(w.classes()).toContain('lit')
    expect(w.find('.title').text()).toBe('Drop to upload')
    await w.trigger('dragleave')
    expect(w.classes()).not.toContain('lit')
    w.unmount()
  })

  it('a pasted file goes to the zone shown last; a paste of text is left alone', () => {
    const under = mount(DropZone, { props: { accept: 'image/*' } })
    const over = mount(DropZone, { props: { accept: 'image/*' } })
    expect(paste([png()]).defaultPrevented).toBe(true)
    expect(over.emitted('files')).toHaveLength(1)
    expect(under.emitted('files')).toBeUndefined()
    expect(paste([]).defaultPrevented).toBe(false)
    over.unmount()
    paste([png()])
    expect(under.emitted('files')).toHaveLength(1)
    under.unmount()
  })
})
