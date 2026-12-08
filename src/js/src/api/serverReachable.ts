/**
 * Whether the app server answers. The page is served apart from it (by nginx), so it can load while the server is
 * down, say starting up or running migrations: then the app shows a notice and waits, instead of empty screens.
 */
import { ref } from 'vue'

const PROBE_URL = '/api/auth/status'
const RETRY_MS = 3000
const HTTP_SERVER_ERROR = 500

/** True while the server can't be reached. */
export const serverDown = ref(false)

/** Whether a response came from the server itself: its own errors are JSON, a proxy's "no server" page isn't. */
export function fromServer(res: Response): boolean {
  return res.status < HTTP_SERVER_ERROR || (res.headers.get('content-type') ?? '').includes('application/json')
}

async function answers(): Promise<boolean> {
  try {
    return fromServer(await fetch(PROBE_URL, { credentials: 'same-origin' }))
  } catch {
    return false
  }
}

async function waitUntilUp(): Promise<void> {
  while (!(await answers())) {
    serverDown.value = true
    await new Promise(resolve => setTimeout(resolve, RETRY_MS))
  }
  serverDown.value = false
}

/** Resolves once the server answers; the app loads nothing before then. */
export const serverReady: Promise<void> = waitUntilUp()

/** After a request got no answer from the server: when it really is down, show the notice and reload once it's back. */
export async function checkServer(): Promise<void> {
  if (serverDown.value || (await answers())) return
  await waitUntilUp()
  location.reload()
}
