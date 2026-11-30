import { expect, test } from './fixtures'
import { dropImages, newThread, pickModel, replies, send, setMode } from './studio'

test('Images sent at 0 keeps chosen images out of a reference video; attachments still go', async ({ page, mock }) => {
  // Regression: reference-to-video models got every chosen image, whatever the slider said
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await pickModel(page, 'Video', 'Venice: Mock Ref Video (refs→video)')
  await setMode(page, 'Image')
  await send(page, 'a castle')
  const card = replies(page).last().locator('.media-item.image')
  await expect(card.locator('img')).toBeVisible()
  const tile = page.locator('.compose .att.plan').first()
  await tile.click()
  await expect(tile).toHaveAttribute('aria-pressed', 'true')

  await setMode(page, 'Video')
  await page.locator('.isection', { hasText: 'Images sent' }).locator('input[type=range]').last().fill('0')
  await expect(page.locator('.isection', { hasText: 'Images sent' })).toContainText('None')
  await dropImages(page, [['green']])
  await expect(page.locator('.compose .note')).toHaveText('')
  await send(page, 'the castle at night')
  await expect.poll(async () => (await mock.requests('/video/queue')).length).toBe(1)
  const [queued] = await mock.requests('/video/queue')
  expect((queued?.body as { reference_image_urls?: unknown[] }).reference_image_urls).toHaveLength(1)
})

test('the References bar: a click picks an image, the chip folds the bar away', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await send(page, 'a castle')
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
  const tile = page.locator('.compose .att.plan').first()
  await expect(tile).toHaveAttribute('aria-pressed', 'false')
  await tile.click()
  await expect(tile).toHaveAttribute('aria-pressed', 'true')
  await tile.click()
  await expect(tile).toHaveAttribute('aria-pressed', 'false')
  const chip = page.locator('.compose .refchip')
  await chip.click()
  await expect(page.locator('.compose .att.plan')).toHaveCount(0)
  await chip.click()
  await expect(page.locator('.compose .att.plan')).toHaveCount(1)
})

// A 1×1 PNG, enough for a character's reference image
const PIXEL = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)

test('a character chip leaves her out of one prompt, then the bar is back on automatic', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await send(page, 'a castle')
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
  const made = (await (
    await page.request.post('/api/characters', { data: { name: 'Linh', description: 'Red scarf' } })
  ).json()) as {
    id: number
  }
  await page.request.post(`/api/characters/${String(made.id)}/images`, {
    multipart: { file: { name: 'a.png', mimeType: 'image/png', buffer: PIXEL } },
  })
  const { conversations } = (await (await page.request.get('/api/chat/conversations')).json()) as {
    conversations: { id: string }[]
  }
  await page.request.patch(`/api/chat/conversations/${conversations[0]?.id ?? ''}`, {
    data: { character_ids: [made.id] },
  })
  await page.reload()

  const chip = page.locator('.compose .castchip')
  await expect(chip).toHaveAttribute('aria-pressed', 'true')
  await chip.click()
  await expect(chip).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('.compose .att.plan', { has: page.locator('img') })).toHaveCount(1) // her image left the bar
  await send(page, 'the castle at night')
  await expect(replies(page)).toHaveCount(2)
  await expect(chip).toHaveAttribute('aria-pressed', 'true') // automatic again
})
