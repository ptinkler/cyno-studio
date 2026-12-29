import { expect, test } from './fixtures'
import { dropImages, newThread, pickModel, replies, send, setMode } from './studio'

test('two quick drops on a new thread all go with the message', async ({ page, mock }) => {
  // Regression: each drop created its own thread, so the send failed with "Attachment not found"
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await dropImages(page, [['red'], ['blue']])
  await expect(page.locator('.compose .note')).toHaveText('')
  await send(page, 'blend these')
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
  await expect(page.getByText('Attachment not found')).toHaveCount(0)
  const [edit] = await mock.requests('/image/multi-edit')
  expect((edit?.body as { images: unknown[] }).images).toHaveLength(2)
})

test('a picture attached in one chat goes with a message sent from another', async ({ page, mock }) => {
  // Regression: its file stayed in the first chat, so the send failed with "Attachment not found" and lost the prompt
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await dropImages(page, [['red']])
  await expect(page.locator('.compose .att')).toHaveCount(1)
  await expect(page.locator('.compose .att.uploading')).toHaveCount(0)
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.locator('.compose .att')).toHaveCount(1)
  await setMode(page, 'Image')
  await send(page, 'make it blue')
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
  expect(await mock.requests('/image/multi-edit')).toHaveLength(1)
})

test('a refused send gives the prompt back', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await page.route('**/api/chat/conversations/*/messages', route =>
    route.fulfill({ status: 400, json: { detail: 'Attachment not found: remove it and add it again' } }),
  )
  await dropImages(page, [['red']])
  await expect(page.locator('.compose .att.uploading')).toHaveCount(0)
  await send(page, 'a long prompt')
  await expect(page.getByText('Attachment not found')).toBeVisible()
  await expect(page.locator('.compose .ed')).toHaveText('a long prompt')
  await expect(page.locator('.compose .att')).toHaveCount(1)
})
