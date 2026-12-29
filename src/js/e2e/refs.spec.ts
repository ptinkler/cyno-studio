import type { Page } from '@playwright/test'
import { expect, test } from './fixtures'
import { dropImages, newThread, pickModel, replies, send, setMode } from './studio'

/** A character with two pictures. */
async function makeMira(page: Page): Promise<void> {
  await page.goto('/')
  await page.evaluate(async () => {
    const made = await fetch('/api/characters', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Mira', description: '' }),
    })
    const { id } = (await made.json()) as { id: number }
    for (const color of ['red', 'blue']) {
      const canvas = new OffscreenCanvas(16, 16)
      const ctx = canvas.getContext('2d')
      if (ctx) {
        ctx.fillStyle = color
        ctx.fillRect(0, 0, 16, 16)
      }
      const form = new FormData()
      form.append('file', await canvas.convertToBlob({ type: 'image/png' }), `${color}.png`)
      await fetch(`/api/characters/${String(id)}/images`, { method: 'POST', body: form })
    }
  })
}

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

test('@ in Image mode brings a character’s pictures as one grid and names them in the prompt', async ({
  page,
  mock,
}) => {
  await makeMira(page)
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  const box = page.locator('.compose .ed')
  await box.click()
  await page.keyboard.type('portrait of @mir')
  await expect(page.locator('.atmenu button')).toHaveText(['Mira'])
  await page.keyboard.press('Enter')
  await page.keyboard.type('at dawn')
  await expect(page.locator('.compose .att')).toHaveCount(1)
  await expect(page.locator('.compose .att.uploading')).toHaveCount(0)
  await expect(box.locator('.pill')).toHaveText('Mira')
  await page.keyboard.type(', smiling')
  await page.locator('.compose .sendbtn').click()
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
  await expect(page.locator('.msg-user').last()).toContainText('portrait of Mira (image 1)')
  const sent = JSON.stringify(await mock.requests('/image/multi-edit'))
  expect(sent).toContain('at dawn, smiling')
})

test('@ in Video mode sends a character as a reference, named in the prompt', async ({ page, mock }) => {
  await makeMira(page)
  await newThread(page)
  await pickModel(page, 'Video', 'Venice: Mock Ref Video (refs→video)')
  await setMode(page, 'Video')
  await page.locator('.compose .ed').click()
  await page.keyboard.type('@mir')
  await expect(page.locator('.atmenu button')).toHaveText(['Mira'])
  await page.keyboard.press('Enter')
  await page.keyboard.type('waves')
  await expect(page.locator('.compose .att')).toHaveCount(1)
  await expect(page.locator('.compose .att.uploading')).toHaveCount(0)
  await page.locator('.compose .sendbtn').click()
  await expect.poll(async () => (await mock.requests('/video/queue')).length).toBe(1)
  const [queued] = await mock.requests('/video/queue')
  const body = queued?.body as { prompt?: string; reference_image_urls?: unknown[] }
  expect(body.prompt).toBe('Mira <Image 1> waves')
  expect(body.reference_image_urls).toHaveLength(1)
})

test('in Auto the chat model’s video gets a character as a reference', async ({ page, mock }) => {
  await makeMira(page)
  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Director')
  await pickModel(page, 'Video', 'Venice: Mock Ref Video (refs→video)')
  await setMode(page, 'Auto')
  await page.getByRole('button', { name: 'Add character' }).click()
  await page.getByText('Mira', { exact: true }).last().click()
  await page.keyboard.press('Escape')
  await send(page, 'Mira waves')
  await expect.poll(async () => (await mock.requests('/video/queue')).length).toBe(1)
  const [queued] = await mock.requests('/video/queue')
  const body = queued?.body as { prompt?: string; reference_image_urls?: unknown[] }
  expect(body.prompt).toBe('Mira <Image 1> waves')
  expect(body.reference_image_urls).toHaveLength(1)
})
