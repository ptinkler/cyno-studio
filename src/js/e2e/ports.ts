// Each Playwright worker has its own app and mock providers, so tests running side by side share nothing.

export const WORKERS = 2

export interface Urls {
  app: string
  mock: string
  appPort: number
  mockPort: number
}

export function urlsFor(slot: number): Urls {
  const mockPort = 5056 + 2 * slot
  const appPort = mockPort + 1
  return { app: `http://127.0.0.1:${String(appPort)}`, mock: `http://127.0.0.1:${String(mockPort)}`, appPort, mockPort }
}

/** This process's servers: Playwright numbers its workers' slots in TEST_PARALLEL_INDEX. */
export const urls = urlsFor(Number(process.env['TEST_PARALLEL_INDEX'] ?? 0))
