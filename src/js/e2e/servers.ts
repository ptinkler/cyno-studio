import { spawn } from 'node:child_process'
import type { ChildProcess } from 'node:child_process'
import { urlsFor, WORKERS } from './ports'

// Starts each worker's mock providers and app for the whole run, and stops them after (a Playwright global setup).
// Playwright's own `webServer` first asks whether each port already answers, and where a closed port is not
// refused but silently dropped (sandboxes, some VPNs) that question waits out a long timeout: minutes per run.
// Asking with a short timeout and starting at once avoids it. A server already answering stops the run: it was not
// started for this run, so what it holds and how it is configured are unknown.

const REPO = '../..'
const ASK_MS = 400 // one question to a server
const START_MS = 60_000 // how long a server may take to come up

interface Server {
  module: string
  args: string[]
  url: string
}
const SERVERS: readonly Server[] = Array.from({ length: WORKERS }, (_, slot) => urlsFor(slot)).flatMap(
  ({ app, mock, appPort, mockPort }) => [
    { module: 'tests.mock_providers', args: ['--port', String(mockPort)], url: `${mock}/__mock/settings` },
    {
      module: 'scripts.e2e_app',
      args: ['--port', String(appPort), '--mock', mock],
      url: `${app}/api/auth/status`,
    },
  ],
)

async function answers(url: string): Promise<boolean> {
  try {
    await fetch(url, { signal: AbortSignal.timeout(ASK_MS) })
    return true
  } catch {
    return false
  }
}

async function untilUp(server: Server): Promise<void> {
  const deadline = Date.now() + START_MS
  while (Date.now() < deadline) {
    if (await answers(server.url)) return
    await new Promise(done => setTimeout(done, 200))
  }
  throw new Error(`${server.module} did not answer at ${server.url} within ${String(START_MS / 1000)} s`)
}

function launch(server: Server): ChildProcess {
  const args = ['run', '--project', REPO, 'env', 'PYTHONPATH=src/py:.', 'python', '-m', server.module, ...server.args]
  return spawn('uv', args, { cwd: REPO, stdio: 'ignore', detached: true })
}

export default async function globalSetup(): Promise<() => void> {
  for (const { url } of SERVERS) {
    if (await answers(url)) throw new Error(`something already answers at ${url}: stop it, then run the tests again`)
  }
  const running = SERVERS.map(launch)
  const stop = (): void => {
    for (const child of running) {
      // The whole group: `uv run` starts the server as its own child
      if (child.pid) process.kill(-child.pid, 'SIGTERM')
    }
  }
  try {
    await Promise.all(SERVERS.map(untilUp))
  } catch (error) {
    stop()
    throw error
  }
  return stop
}
