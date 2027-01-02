import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import PickMenu from '../components/PickMenu.vue'
import StudioVpnCard from '../components/studio/StudioVpnCard.vue'
import * as vpn from '../composables/vpnApi'

vi.mock('../composables/vpnApi')

const status = {
  vpn: { status: 'running' },
  public_ip: { ip: '203.0.113.7', country: 'United States' },
  server_countries: ['United States'],
  choices: ['United States', 'Japan'],
}

describe('StudioVpnCard', () => {
  beforeEach(() => {
    vi.mocked(vpn.fetchVpnStatus).mockResolvedValue(status)
  })

  it('switches to the picked country, and offers nothing to do for the current one', async () => {
    vi.mocked(vpn.switchVpnCountry).mockResolvedValue({ ok: true, message: 'Switching to Japan' })
    const w = mount(StudioVpnCard)
    await flushPromises()
    const button = () => w.findAll('button').find(b => b.text() === 'Switch country')
    expect(button()?.attributes('disabled')).toBeDefined()
    w.findComponent(PickMenu).vm.$emit('update:modelValue', 'Japan')
    await flushPromises()
    await button()?.trigger('click')
    await flushPromises()
    expect(vpn.switchVpnCountry).toHaveBeenCalledWith('Japan')
    expect(w.text()).toContain('Switching to Japan')
  })

  it('shows why a switch failed', async () => {
    vi.mocked(vpn.switchVpnCountry).mockRejectedValue(new Error('Cannot reach Gluetun'))
    const w = mount(StudioVpnCard)
    await flushPromises()
    w.findComponent(PickMenu).vm.$emit('update:modelValue', 'Japan')
    await flushPromises()
    await w
      .findAll('button')
      .find(b => b.text() === 'Switch country')
      ?.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('Cannot reach Gluetun')
  })
})
