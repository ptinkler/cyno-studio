import type { Page } from '@playwright/test'
import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send, setMode } from './studio'

// The Studio fits the window: the side panels give way on a narrow one and nothing runs off the page.

const noSidewaysScroll = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)

test.describe('a phone-sized window', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('the panels start as rails and the composer has room', async ({ page }) => {
    await newThread(page)
    await expect(page.locator('.side.collapsed')).toHaveCount(2)
    const box = await page.locator('.compose').boundingBox()
    expect(box?.width).toBeGreaterThan(250)
    expect(await noSidewaysScroll(page)).toBe(true)
  })

  test('a chat works, with the inspector opened over it to pick the model and closed again', async ({ page }) => {
    await newThread(page)
    await page.locator('.side.right .rail').click()
    await pickModel(page, 'Chat', 'Venice: Mock Chat')
    await page.getByRole('button', { name: 'Collapse inspector' }).click()
    await expect(page.locator('.side.right')).toHaveClass(/collapsed/)
    await setMode(page, 'Auto')
    await send(page, 'hello from a small screen')
    await expect(replies(page).last()).toContainText('You said: hello from a small screen')
    const box = await replies(page).last().boundingBox()
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(390)
    expect(await noSidewaysScroll(page)).toBe(true)
  })

  test('the sidebar opens over the chat and closes again', async ({ page }) => {
    await newThread(page)
    await page.locator('.side:not(.right) .rail').click()
    const left = page.locator('.side:not(.right)')
    await expect(left).not.toHaveClass(/collapsed/)
    expect((await left.locator('.panel').boundingBox())?.width).toBeGreaterThan(250)
    expect(await noSidewaysScroll(page)).toBe(true)
    await left.getByRole('button', { name: 'Collapse sidebar' }).click()
    await expect(left).toHaveClass(/collapsed/)
  })

  test('the inspector opens over the chat from the right edge', async ({ page }) => {
    await newThread(page)
    await page.locator('.side.right .rail').click()
    const panel = page.locator('.side.right .panel')
    await expect(panel).toBeVisible()
    const box = await panel.boundingBox()
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(390)
    expect(await noSidewaysScroll(page)).toBe(true)
  })
})

test('the thread filters fit the sidebar on a small laptop', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 700 })
  await newThread(page)
  const side = await page.locator('.side:not(.right)').boundingBox()
  const filter = page.locator('.side:not(.right) .nfilter')
  const sideRight = (side?.x ?? 0) + (side?.width ?? 0)
  for (const pill of await filter.locator('> *').all()) {
    const box = await pill.boundingBox()
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(sideRight)
  }
})

test('a window narrowed after loading folds the panels away', async ({ page }) => {
  await newThread(page)
  await expect(page.locator('.side.collapsed')).toHaveCount(0)
  await page.setViewportSize({ width: 600, height: 800 })
  await expect(page.locator('.side.collapsed')).toHaveCount(2)
  await page.setViewportSize({ width: 1200, height: 800 })
  await page.locator('.side:not(.right) .rail').click() // the user's own choice is not undone by widening again
  await expect(page.locator('.side:not(.right)')).not.toHaveClass(/collapsed/)
})

// The mock pictures are tiny: these are larger than any window, one tall and one wide
for (const [shape, width, height] of [
  ['tall', 2000, 6000],
  ['wide', 6000, 2000],
] as const) {
  for (const window of [
    { width: 1280, height: 720 },
    { width: 390, height: 844 },
  ]) {
    test(`a ${shape} picture shows whole in the viewer at ${String(window.width)}px`, async ({ page }) => {
      await newThread(page)
      await pickModel(page, 'Image', 'Venice: Mock Image')
      await setMode(page, 'Image')
      await send(page, 'a large picture')
      await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()

      const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${String(width)}" height="${String(height)}"><rect width="100%" height="100%" fill="teal"/></svg>`
      await page.route('**/*', route =>
        route.request().resourceType() === 'image'
          ? route.fulfill({ contentType: 'image/svg+xml', body: svg })
          : route.fallback(),
      )
      await page.setViewportSize(window)
      await page.goto('/media')
      const tile = page.locator('.media-grid .tile').first()
      await expect(tile).toHaveAttribute('data-ratio', width > height ? '3:1' : '1:3')
      // Its ratio shows only while it's pointed at
      const badge = () => tile.evaluate(el => getComputedStyle(el, '::after').content)
      await page.mouse.move(0, 0)
      expect(await badge()).toBe('none')
      await tile.hover()
      expect(await badge()).toContain(width > height ? '3:1' : '1:3')
      await tile.click()
      const picture = page.locator('.gm-media img')
      await expect.poll(() => picture.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(width)

      const card = await page.locator('.gm-card').boundingBox()
      const box = await picture.boundingBox()
      if (!card || !box) throw new Error('the viewer is not showing')
      expect(box.x).toBeGreaterThanOrEqual(card.x)
      expect(box.y).toBeGreaterThanOrEqual(card.y)
      expect(box.x + box.width).toBeLessThanOrEqual(card.x + card.width)
      expect(box.y + box.height).toBeLessThanOrEqual(card.y + card.height)
      expect(box.width / box.height).toBeCloseTo(width / height, 1)
    })
  }
}
