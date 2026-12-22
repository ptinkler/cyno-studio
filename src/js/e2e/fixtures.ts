import { test as base, expect } from '@playwright/test'
import type { APIRequestContext } from '@playwright/test'

// What every end-to-end test gets: the app on an empty data folder, a signed-in page with a Venice key (pointed at
// the mock), and the mock's control API, reset before the test.

const MOCK = 'http://127.0.0.1:5056'
const APP = 'http://127.0.0.1:5057'

/** One request the app sent to a mock provider. */
interface MockRequest {
  provider: string
  method: string
  path: string
  body: unknown
  params: Record<string, string>
}

class Mock {
  constructor(private readonly http: APIRequestContext) {}

  async reset(): Promise<void> {
    await this.http.post(`${MOCK}/__mock/reset`)
  }

  /** Turn behaviour knobs (see tests/mock_providers/state.py `Settings`). */
  async settings(changes: Record<string, number>): Promise<void> {
    expect((await this.http.post(`${MOCK}/__mock/settings`, { data: changes })).ok()).toBe(true)
  }

  /** What the app sent, oldest first; only requests whose path ends with `path` when given. */
  async requests(path?: string): Promise<MockRequest[]> {
    const reply = await this.http.get(`${MOCK}/__mock/requests`, { params: path ? { path } : {} })
    return ((await reply.json()) as { requests: MockRequest[] }).requests
  }
}

export const test = base.extend<{ mock: Mock }>({
  // Automatic: every test starts from a reset mock, whether or not it reads the mock itself
  mock: [
    async ({ playwright }, use) => {
      const http = await playwright.request.newContext()
      const mock = new Mock(http)
      await mock.reset()
      await use(mock)
      await http.dispose()
    },
    { auto: true },
  ],
  page: async ({ page }, use) => {
    // Only the e2e app has this route, so a server holding someone's real data fails here, before anything is written
    expect((await page.request.post(`${APP}/__e2e/reset`)).ok()).toBe(true)
    expect((await page.request.post('/api/auth/dev-login')).ok()).toBe(true)
    const me = (await (await page.request.get('/api/auth/providers')).json()) as { user: { email: string } | null }
    expect(me.user?.email).toBe('e2e@local')
    expect(
      (await page.request.put('/api/keys', { data: { keys: { venice: 'mock-key', pollo: '', openrouter: '' } } })).ok(),
    ).toBe(true)
    await use(page)
  },
})

export { expect }
