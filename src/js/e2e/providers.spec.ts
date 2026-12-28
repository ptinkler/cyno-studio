import { expect, test } from './fixtures'
import type { Page } from '@playwright/test'
import { newThread, pickModel, pickOption, replies, send, setMode } from './studio'

// Pollo and OpenRouter through their mocks: a picture comes back, a failed job says why, a chat streams.

async function withAllProviders(page: Page): Promise<void> {
  const keys = { venice: 'mock-key', pollo: 'mock-key', openrouter: 'mock-key' }
  expect((await page.request.put('/api/keys', { data: { keys } })).ok()).toBe(true)
  await newThread(page)
  await page.reload()
}

test('a Pollo picture comes back, sent to that model', async ({ page, mock }) => {
  await withAllProviders(page)
  await pickModel(page, 'Image', 'Pollo: Seedream 5.5')
  await setMode(page, 'Image')
  await send(page, 'a purple fox')
  await expect(replies(page).last().locator('img').first()).toBeVisible()
  const [sent] = await mock.requests('/seedream-5-5/image')
  expect(sent?.body).toMatchObject({ input: { prompt: 'a purple fox' } })
  // It cost a third of a credit: on the reply, and in the chat's total
  await expect(replies(page).last().getByRole('button', { name: 'Cost breakdown' })).toHaveText('$0.02')
  await expect(page.locator('.bseg.spent')).toContainText('$0.02')
})

test('a Pollo picture gets the picked quality and mode', async ({ page, mock }) => {
  await withAllProviders(page)
  await pickModel(page, 'Image', 'Pollo: GPT Image 2.6')
  await setMode(page, 'Image')
  await expect(page.getByLabel('Seed')).toBeHidden() // GPT Image takes no seed
  await pickOption(page, 'Quality', 'high')
  await pickOption(page, 'Mode', 'sunburst')
  await send(page, 'a purple fox')
  await expect(replies(page).last().locator('img').first()).toBeVisible()
  const [sent] = await mock.requests('/gpt-image-2-6/image')
  expect(sent?.body).toMatchObject({ input: { prompt: 'a purple fox', quality: 'high', mode: 'sunburst' } })
})

test('a Pollo picture gets the picked seed', async ({ page, mock }) => {
  await withAllProviders(page)
  await pickModel(page, 'Image', 'Pollo: Pollo Journey 8.2')
  await setMode(page, 'Image')
  await expect(page.getByLabel('Quality')).toBeHidden()
  await page.getByLabel('Seed').fill('42')
  await send(page, 'a purple fox')
  await expect(replies(page).last().locator('img').first()).toBeVisible()
  const [sent] = await mock.requests('/pollojourney-v8-2-image/image')
  expect(sent?.body).toMatchObject({ input: { prompt: 'a purple fox', seed: 42 } })
})

test('a failed Pollo job says why', async ({ page, mock }) => {
  await mock.settings({ pollo_fail: 1 })
  await withAllProviders(page)
  await pickModel(page, 'Image', 'Pollo: Seedream 5.5')
  await setMode(page, 'Image')
  await send(page, 'a purple fox')
  await expect(replies(page).last()).toContainText('Mock: generation failed')
})

test('an OpenRouter chat streams its reply', async ({ page }) => {
  await withAllProviders(page)
  await pickModel(page, 'Chat', 'OpenRouter: Mock Router Chat')
  await setMode(page, 'Auto')
  await send(page, 'hello there')
  await expect(replies(page).last()).toContainText('You said: hello there')
})

test('an OpenRouter picture comes back', async ({ page }) => {
  await withAllProviders(page)
  await pickModel(page, 'Image', 'OpenRouter: Mock Router Image')
  await setMode(page, 'Image')
  await send(page, 'a gold coin')
  await expect(replies(page).last().locator('img').first()).toBeVisible()
})
