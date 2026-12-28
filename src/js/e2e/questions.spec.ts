import type { Page } from '@playwright/test'
import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send, setMode } from './studio'

// The chat model can stop to ask: the answer goes in the same reply, which carries on from there.

async function ask(page: Page): Promise<void> {
  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Asker')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  for (const [n, prompt] of ['a robot', 'a robot from the side'].entries()) {
    await setMode(page, 'Image')
    await send(page, prompt)
    await expect(replies(page)).toHaveCount(n + 1)
    await expect(replies(page).last().locator('.media-grid img')).toHaveCount(1)
    await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')
  }
  await setMode(page, 'Auto')
  await send(page, 'move the arms')
  await expect(replies(page).nth(2)).toContainText('Which picture should I start from?')
}

test('a question offers its pictures, and the same reply carries on from the answer', async ({ page, mock }) => {
  await ask(page)
  const reply = replies(page).nth(2)
  const answers = reply.getByRole('group', { name: 'Answers' })
  await expect(answers.locator('.options button')).toHaveText(['Picture 1', 'Picture 2', 'Start afresh'])
  await expect(answers.locator('img')).toHaveCount(2)
  await expect(reply.locator('.media-grid')).toHaveCount(0)

  await page.reload() // the question waits
  await setMode(page, 'Image') // the answer still goes to the chat model
  await page.locator('.compose .ed').fill('a draft')
  await answers.getByRole('button', { name: 'Picture 1' }).click()
  await expect(reply).toContainText('You picked: Picture 1')
  await expect(reply.locator('.media-grid img')).toHaveCount(1)
  await expect(reply).toContainText('Here it is.')
  await expect(replies(page)).toHaveCount(3)
  await expect(page.locator('.msg-user')).toHaveCount(3)
  await expect(page.locator('.compose .ed')).toHaveText('a draft')
  await expect(answers).toHaveCount(0)

  const { messages } = (await mock.requests('/chat/completions')).at(-1)?.body as { messages: { content: unknown }[] }
  const told = messages.map(m => m.content).find(c => typeof c === 'string' && c.startsWith('{"answer"'))
  expect(told).toMatch(/^\{"answer": "Picture 1", "picture": "\w+"\}$/)
  await page.reload()
  await expect(reply).toContainText('You picked: Picture 1')
})

test('an answer can be typed, and a new message skips the question', async ({ page }) => {
  await ask(page)
  await replies(page).nth(2).getByLabel('Your own answer').fill('the second, from above')
  await page.keyboard.press('Enter')
  await expect(replies(page).nth(2)).toContainText('You answered: the second, from above')
  await expect(replies(page).nth(2)).toContainText('Here it is.')

  await send(page, 'again')
  const skipped = replies(page).nth(3).getByRole('group', { name: 'Answers' })
  await expect(skipped).toBeVisible()
  await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')
  await send(page, 'never mind')
  await expect(replies(page)).toHaveCount(5)
  await expect(skipped.getByRole('button').first()).toBeDisabled()
})
