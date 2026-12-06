import { expect, test } from './fixtures'
import { pickModel, send } from './studio'

// A long gallery pages in as it scrolls, to its last tile, each page asked for once.

const TOTAL = 96

test('a gallery of many videos loads every page as it scrolls', async ({ page }) => {
  await page.goto('/?new=gallery')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await send(page, 'a gallery picture')
  await expect(page.locator('.media-grid .tile:not(.state) img')).toBeVisible()
  // The library answers slowly with a chat of videos only
  const offsets: number[] = []
  await page.route('**/api/media?*', async route => {
    const url = new URL(route.request().url())
    const n = url.searchParams.get('kind') === 'video' ? TOTAL : 0
    const offset = Number(url.searchParams.get('offset') ?? 0)
    const limit = Number(url.searchParams.get('limit') ?? 30)
    if (n) offsets.push(offset)
    await new Promise(done => setTimeout(done, 300))
    const ids = Array.from({ length: n }, (_, i) => i).slice(offset, offset + limit)
    await route.fulfill({
      json: {
        items: ids.map(i => ({
          id: `chat:c:v${String(i)}.mp4`,
          kind: 'video',
          source: 'generated',
          origin: 'chat',
          name: `v${String(i)}.mp4`,
          url: `/nothing/v${String(i)}.mp4`,
          thumb_url: `/nothing/v${String(i)}.jpg`,
          created_at: '2026-12-01T00:00:00Z',
        })),
        total: n,
        offset,
        choices: { models: [], chats: [] },
        counts: { image: 0, video: TOTAL },
        fresh: true,
      },
    })
  })
  await page.reload()
  await page.getByRole('tab', { name: /Videos/ }).click()
  const tiles = page.locator('.media-grid .tile:not(.state)')
  await expect(tiles.first()).toBeVisible()
  await expect(async () => {
    await page.locator('.mbody').evaluate(el => {
      el.scrollTop = el.scrollHeight
    })
    await expect(tiles).toHaveCount(TOTAL, { timeout: 500 })
  }).toPass()
  expect(offsets).toEqual([0, 30, 60, 90])
})
