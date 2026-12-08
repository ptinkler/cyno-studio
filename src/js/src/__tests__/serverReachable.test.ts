import { describe, it, expect, vi, afterEach } from 'vitest'

const reply = (status: number, type: string) => ({ status, headers: new Headers({ 'content-type': type }) })

// The module probes the server as soon as it is imported, so each test sets up fetch first and imports afresh.
async function load(...replies: ReturnType<typeof reply>[]) {
  vi.resetModules()
  vi.useFakeTimers()
  const reload = vi.fn()
  vi.stubGlobal('location', { reload })
  const queue = [...replies]
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(queue.length > 1 ? queue.shift() : queue[0])),
  )
  return { mod: await import('../api/serverReachable'), reload }
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('serverReachable', () => {
  it("tells the server's own errors (JSON) from a proxy's page for a missing server", async () => {
    const { mod } = await load(reply(200, 'application/json'))
    expect(mod.fromServer(new Response('{}', { status: 503, headers: { 'content-type': 'application/json' } }))).toBe(
      true,
    )
    expect(mod.fromServer(new Response('<html>', { status: 502, headers: { 'content-type': 'text/html' } }))).toBe(
      false,
    )
    expect(mod.fromServer(new Response('', { status: 404 }))).toBe(true)
  })

  it('holds the app back while the server is down and lets it load once it answers', async () => {
    const { mod } = await load(reply(502, 'text/html'), reply(200, 'application/json'))
    let ready = false
    void mod.serverReady.then(() => (ready = true))
    await vi.waitFor(() => {
      expect(mod.serverDown.value).toBe(true)
    })
    expect(ready).toBe(false)
    await vi.advanceTimersByTimeAsync(3000)
    expect(ready).toBe(true)
    expect(mod.serverDown.value).toBe(false)
  })

  it('reloads the page when the server comes back after going away', async () => {
    const { mod, reload } = await load(
      reply(200, 'application/json'),
      reply(502, 'text/html'),
      reply(502, 'text/html'),
      reply(200, 'application/json'),
    )
    await mod.serverReady
    const checked = mod.checkServer()
    await vi.waitFor(() => {
      expect(mod.serverDown.value).toBe(true)
    })
    await vi.advanceTimersByTimeAsync(3000)
    await checked
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('does nothing when the server answers after all', async () => {
    const { mod, reload } = await load(reply(200, 'application/json'))
    await mod.serverReady
    await mod.checkServer()
    expect(mod.serverDown.value).toBe(false)
    expect(reload).not.toHaveBeenCalled()
  })
})
