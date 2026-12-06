import { expect, test } from './fixtures'
import type { Page } from '@playwright/test'
import { newThread, pickModel, replies, send, setMode } from './studio'

// Pollo and OpenRouter through their mocks: a picture comes back, a failed job says why, a chat streams.

async function withAllProviders(page: Page): Promise<void> {
  const keys = { venice: 'mock-key', pollo: 'mock-key', openrouter: 'mock-key' }
  expect((await page.request.put('/api/keys', { data: { keys } })).ok()).toBe(true)
  await newThread(page)
  await page.reload()
}

test('a Pollo picture comes back, sent to that model', async ({ page, mock }) => {
  await withAllProviders(page)
  await pickModel(page, 'Image', 'Pollo: Seedream 4.5')
  await setMode(page, 'Image')
  await send(page, 'a purple fox')
  await expect(replies(page).last().locator('img').first()).toBeVisible()
  const [sent] = await mock.requests('/seedream-4-5/image')
  expect(sent?.body).toMatchObject({ input: { prompt: 'a purple fox' } })
})

test('a failed Pollo job says why', async ({ page, mock }) => {
  await mock.settings({ pollo_fail: 1 })
  await withAllProviders(page)
  await pickModel(page, 'Image', 'Pollo: Seedream 4.5')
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
