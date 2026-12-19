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

test('a Venice reference model offers its pictures to mention and gets them in its own naming', async ({
  page,
  mock,
}) => {
  await newThread(page)
  await pickModel(page, 'Video', 'Venice: Mock Ref Video (refs→video)')
  await setMode(page, 'Video')
  await dropImages(page, [['red'], ['blue']])
  await page.getByRole('button', { name: 'Mention a reference' }).click()
  await expect(page.locator('.atmenu button')).toHaveText(['Image 1', 'Image 2'])
  await page.locator('.atmenu').dispatchEvent('mouseleave')
  await send(page, '[@image2] chases [@image1]')
  await expect.poll(async () => (await mock.requests('/video/queue')).length).toBe(1)
  const [queued] = await mock.requests('/video/queue')
  const body = queued?.body as { prompt?: string; reference_image_urls?: unknown[] }
  expect(body.prompt).toBe('<Image 2> chases <Image 1>')
  expect(body.reference_image_urls).toHaveLength(2)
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
