import { expect, test } from './fixtures'
import { dropImages, newThread, pickModel, replies, send, setMode } from './studio'

test('a reference video gets the pictures attached to the prompt, not the chat’s others', async ({ page, mock }) => {
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await pickModel(page, 'Video', 'Venice: Mock Ref Video (refs→video)')
  await setMode(page, 'Image')
  await send(page, 'a castle')
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()

  await setMode(page, 'Video')
  await dropImages(page, [['green']])
  await expect(page.locator('.compose .note')).toHaveText('')
  await send(page, 'the castle at night')
  await expect.poll(async () => (await mock.requests('/video/queue')).length).toBe(1)
  const [queued] = await mock.requests('/video/queue')
  expect((queued?.body as { reference_image_urls?: unknown[] }).reference_image_urls).toHaveLength(1)
})

test('the composer offers no chat pictures to pick and no Chat mode', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await send(page, 'a castle')
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
  await expect(page.locator('.compose .att')).toHaveCount(0)
  await expect(page.locator('.compose .modes button', { hasText: /^Chat$/ })).toHaveCount(0)
})
