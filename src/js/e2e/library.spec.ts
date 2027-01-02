import { readFile } from 'node:fs/promises'
import type { Page } from '@playwright/test'
import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send } from './studio'

// The things a user keeps between chats: characters, instruction snippets, spaces and presets.

const dialog = (page: Page) => page.getByRole('dialog')

test('a character can be created, edited and deleted', async ({ page }) => {
  await page.goto('/characters')
  await page.getByRole('button', { name: 'New character' }).click()
  await dialog(page).getByLabel('Name').fill('Linh')
  await dialog(page).getByLabel('Description').fill('Tall, silver braid, green coat')
  await dialog(page).getByRole('button', { name: 'Create' }).click()
  const card = page.locator('.gcard', { hasText: 'Linh' })
  await expect(card).toContainText('Tall, silver braid')

  await page.reload()
  await page.locator('.gcard', { hasText: 'Linh' }).click()
  await dialog(page).getByLabel('Description').fill('Short copper hair')
  await dialog(page).getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.locator('.gcard', { hasText: 'Linh' })).toContainText('Short copper hair')

  await page.locator('.gcard', { hasText: 'Linh' }).click()
  await dialog(page).getByRole('button', { name: 'Delete' }).click()
  await page
    .getByRole('dialog', { name: /^Delete/ })
    .getByRole('button', { name: 'Delete' })
    .click()
  await expect(page.locator('.gcard', { hasText: 'Linh' })).toHaveCount(0)
})

test('Esc closes only the topmost dialog over the character editor', async ({ page }) => {
  await page.goto('/characters')
  await page.getByRole('button', { name: 'New character' }).click()
  await dialog(page).getByLabel('Name').fill('Linh')
  await dialog(page).getByRole('button', { name: 'Create' }).click()
  await page.locator('.gcard', { hasText: 'Linh' }).click()
  const editor = page.getByRole('dialog', { name: 'Character' })
  await expect(editor).toBeVisible()

  await editor.getByRole('button', { name: 'Delete' }).click()
  const confirm = page.getByRole('dialog', { name: /^Delete/ })
  await expect(confirm).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(confirm).toHaveCount(0)
  await expect(editor).toBeVisible()

  await editor.getByRole('button', { name: 'Choose from your media' }).click()
  const picker = page.getByRole('dialog', { name: 'Add images to the character' })
  await expect(picker).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(picker).toHaveCount(0)
  await expect(editor).toBeVisible()

  await page.keyboard.press('Escape')
  await expect(editor).toHaveCount(0)
})

test('an instruction snippet can be created, found by search and deleted', async ({ page }) => {
  await page.goto('/instructions')
  await page.getByRole('button', { name: 'Snippet' }).click()
  await dialog(page).getByLabel('Name', { exact: true }).fill('Pirate voice')
  await dialog(page).getByLabel('Instructions').fill('Answer like a pirate.')
  await dialog(page).getByRole('button', { name: 'Create' }).click()
  const card = page.locator('.gcard', { hasText: 'Pirate voice' })
  await expect(card).toContainText('Answer like a pirate.')

  await page.getByPlaceholder('Search instructions').fill('no such thing')
  await expect(card).toHaveCount(0)
  await page.getByPlaceholder('Search instructions').fill('pirate')
  await expect(card).toBeVisible()

  await card.click()
  await dialog(page).getByRole('button', { name: 'Delete' }).click()
  await page
    .getByRole('dialog', { name: /^Delete/ })
    .getByRole('button', { name: 'Delete' })
    .click()
  await expect(card).toHaveCount(0)
})

test('a space can be created and shows in the sidebar after a reload', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'New space' }).click()
  await dialog(page).getByLabel('Name').fill('Fantasy novel')
  await dialog(page)
    .getByRole('button', { name: /Create|Save/ })
    .click()
  await expect(page.locator('.side').getByText('Fantasy novel')).toBeVisible()
  await page.reload()
  await expect(page.locator('.side').getByText('Fantasy novel')).toBeVisible()
})

test('a preset made on the Presets page can be picked in a chat', async ({ page }) => {
  await page.goto('/presets')
  await page.getByRole('button', { name: 'New preset' }).click()
  await dialog(page).getByLabel('Name').fill('Page preset')
  await dialog(page)
    .getByRole('button', { name: /Create|Save/ })
    .click()
  await expect(page.locator('.gcard, .card', { hasText: 'Page preset' }).first()).toBeVisible()
  await page.goto('/')
  await page.getByRole('button', { name: 'Presets' }).click()
  await expect(page.getByRole('option', { name: /Page preset/ })).toBeVisible()
})

test('Export can show only galleries, and its zip holds only those', async ({ page }, testInfo) => {
  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Chat')
  await send(page, 'a long story')
  await expect(replies(page).last()).toContainText('You said: a long story')
  await page.goto('/?new=gallery')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await send(page, 'a red barn')
  await expect(page.locator('.media-grid .tile:not(.state) img')).toBeVisible()

  await page.goto('/tools')
  await page.getByRole('button', { name: /Import/ }).click()
  const box = page.getByRole('dialog', { name: 'Import / export chats' })
  await box.getByRole('button', { name: 'Export', exact: true }).click()
  await expect(box.locator('.file-name')).toHaveCount(2)
  await box.getByRole('button', { name: 'Galleries', exact: true }).click()
  await expect(box.locator('.file-name')).toHaveCount(1)
  await box.getByLabel('All galleries (1)').check()
  const download = page.waitForEvent('download')
  await box.getByRole('link', { name: 'Download 1 gallery' }).click()
  const saved = testInfo.outputPath('galleries.zip')
  await (await download).saveAs(saved)
  const zip = await readFile(saved, 'latin1')
  expect(zip).toMatch(/chats\/[0-9a-f]{32}\/img_[0-9a-f]+\.png/)
  expect(new Set(zip.match(/chats\/[0-9a-f]{32}/g)).size).toBe(1)
})
