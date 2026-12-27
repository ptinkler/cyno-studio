import type { Page } from '@playwright/test'
import { expect, test } from './fixtures'
import { newThread, pickModel, send, setMode, replies } from './studio'

// Generated pictures end up where the user looks for them: the thread, the Media library and a gallery.

async function makeImage(page: Page, prompt: string): Promise<void> {
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await send(page, prompt)
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
}

test('a generated image is in the Media library, and its filters narrow it down', async ({ page }) => {
  await makeImage(page, 'a red barn')
  await page.locator('.side').getByText('Media', { exact: true }).click()
  const tiles = page.locator('.media-grid .tile')
  await expect(tiles).toHaveCount(1)
  // Pictures and videos are separate tabs, each with its count
  const tabs = page.locator('.lbar .tabs')
  await expect(tabs.getByRole('tab', { name: /Pictures/ })).toHaveText('Pictures 1')
  await tabs.getByRole('tab', { name: /Videos/ }).click()
  await expect(tiles).toHaveCount(0)
  await tabs.getByRole('tab', { name: /Pictures/ }).click()
  await expect(tiles).toHaveCount(1)

  const bar = page.locator('.mbar')
  await bar.getByRole('button', { name: 'Filter', exact: true }).click()
  const pop = bar.getByRole('dialog', { name: 'Filters' })
  const from = pop.getByRole('group', { name: 'From' })
  await from.getByRole('button', { name: 'Uploaded', exact: true }).click()
  await expect(tiles).toHaveCount(0)
  await from.getByRole('button', { name: 'Generated', exact: true }).click()
  await expect(tiles).toHaveCount(1)
  await bar.getByRole('button', { name: 'Filter', exact: true }).click()

  // The search runs on Enter
  await bar.getByPlaceholder('Search prompts…').fill('zeppelin')
  await bar.getByPlaceholder('Search prompts…').press('Enter')
  await expect(tiles).toHaveCount(0)
  await bar.getByPlaceholder('Search prompts…').fill('barn')
  await bar.getByPlaceholder('Search prompts…').press('Enter')
  await expect(tiles).toHaveCount(1)
})

test('a tile opens the full image, and its thumbnail loads', async ({ page }) => {
  await makeImage(page, 'a quiet harbour')
  await page.goto('/media')
  const thumb = page.locator('.media-grid .tile img')
  await expect(thumb).toBeVisible()
  await expect.poll(() => thumb.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
  await expect(page.locator('.media-grid .tile')).toHaveAttribute('href', /\/api\/chat\/media\/.+\.png$/)
})

test('a gallery thread collects what is generated in it, and keeps it after a reload', async ({ page }) => {
  await page.goto('/?new=gallery')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await expect(page.getByText('Nothing made in this thread yet.')).toBeVisible()
  await send(page, 'a gallery picture')
  await expect(page.locator('.media-grid .tile:not(.state) img')).toBeVisible()
  await page.reload()
  await expect(page.locator('.media-grid .tile:not(.state) img')).toBeVisible()
  await expect(page.getByText('Nothing made in this thread yet.')).toHaveCount(0)
})

test('Download gives what the list shows, under its tab, filters and search', async ({ page }) => {
  await makeImage(page, 'a windmill')
  await makeImage(page, 'a hedgehog')
  await page.goto('/media')
  const bar = page.locator('.mbar')
  await bar.getByPlaceholder('Search prompts…').fill('hedgehog')
  await bar.getByPlaceholder('Search prompts…').press('Enter')
  await expect(page.locator('.media-grid .tile')).toHaveCount(1)
  await page.getByRole('button', { name: 'Download these' }).click()
  const pop = page.getByRole('dialog', { name: 'Download these' })
  const link = pop.getByRole('link', { name: 'Download 1 file' })
  await expect(link).toHaveAttribute('href', '/api/media/download?q=hedgehog&kind=image&layout=folders')
  await pop.getByRole('button', { name: 'One folder' }).click()
  await expect(link).toHaveAttribute('href', /layout=flat$/)
  const [download] = await Promise.all([page.waitForEvent('download'), link.click()])
  expect(download.suggestedFilename()).toMatch(/^media-\d{8}-\d{4}\.zip$/)
  expect((await (await download.createReadStream()).toArray()).length).toBeGreaterThan(0)
  await expect(pop).toHaveCount(0)
})

test('the request of a picture made in a gallery can be read there', async ({ page }) => {
  await page.goto('/?new=gallery')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await send(page, 'a lighthouse at dusk')
  await page.locator('.media-grid .tile:not(.state)').click()
  await page.getByRole('button', { name: 'View request' }).click()
  await expect(page.locator('.req-json').first()).toContainText('a lighthouse at dusk')
})
