import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send, setMode } from './studio'

test('a video renders after a few status checks', async ({ page, mock }) => {
  await newThread(page)
  await pickModel(page, 'Video', 'Venice: Mock Video')
  await setMode(page, 'Video')
  await send(page, 'waves on a beach')
  await expect(replies(page).last().locator('video')).toBeVisible({ timeout: 30_000 })
  expect((await mock.requests('/video/queue')).length).toBe(1)
  expect((await mock.requests('/video/retrieve')).length).toBeGreaterThan(2)
})

test('a failed render shows the provider error', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Video', 'Venice: Mock Broken Video')
  await setMode(page, 'Video')
  await send(page, 'waves on a beach')
  await expect(replies(page).last()).toContainText('Mock: render failed', { timeout: 30_000 })
})

test('the players remember the volume on this device', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Video', 'Venice: Mock Video')
  await setMode(page, 'Video')
  await send(page, 'waves on a beach')
  const video = replies(page).last().locator('video')
  await expect(video).toBeVisible({ timeout: 30_000 })
  await expect(replies(page).last().locator('media-control-bar')).toBeVisible()
  await expect(video).toHaveJSProperty('loop', true)
  await video.evaluate((el: HTMLVideoElement) => {
    el.volume = 0.25
  })
  await page.reload()
  await expect(replies(page).last().locator('video')).toHaveJSProperty('volume', 0.25)
})

test('a fullscreen video fills the screen', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Video', 'Venice: Mock Video')
  await setMode(page, 'Video')
  await send(page, 'waves on a beach')
  const player = replies(page).last().locator('media-controller')
  await expect(player.locator('video')).toBeVisible({ timeout: 30_000 })
  // What the fullscreen button does; the button itself ignores clicks here, as the mock clip doesn't decode
  await player.evaluate(el => el.requestFullscreen())
  await expect.poll(() => page.evaluate(() => document.fullscreenElement?.localName)).toBe('media-controller')
  const gaps = () =>
    player.locator('video').evaluate(el => {
      const { left, top, right, bottom } = el.getBoundingClientRect()
      return [left, top, innerWidth - right, innerHeight - bottom].map(Math.round)
    })
  await expect.poll(gaps).toEqual([0, 0, 0, 0])
  await expect(player.locator('video')).toHaveCSS('object-fit', 'contain')
})
