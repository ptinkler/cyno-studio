import type { Page } from '@playwright/test'
import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send, setMode } from './studio'

// The chat model asks to rewrite a saved instruction: the user is asked first, and only a yes changes it.
const tone = async (page: Page): Promise<string> => {
  const { instructions } = (await (await page.request.get('/api/chat/instructions')).json()) as {
    instructions: { name: string; content: string }[]
  }
  return instructions.find(i => i.name === 'Tone')?.content ?? ''
}

async function askToChange(page: Page): Promise<void> {
  await page.request.post('/api/chat/instructions', { data: { name: 'Tone', content: 'Be brief.' } })
  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Editor')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Auto')
  await send(page, 'make my tone rule terser')
}

test('approving the change updates the saved instruction', async ({ page }) => {
  await askToChange(page)
  const ask = page.getByRole('dialog', { name: 'Change saved instruction?' })
  await expect(ask).toContainText('Be terse.')
  await ask.getByRole('button', { name: 'Approve' }).click()
  await expect(replies(page).last()).toContainText('Here it is.')
  expect(await tone(page)).toBe('Be terse.')
})

test('declining leaves the saved instruction as it was', async ({ page }) => {
  await askToChange(page)
  const ask = page.getByRole('dialog', { name: 'Change saved instruction?' })
  await ask.getByRole('button', { name: 'Cancel' }).click()
  await expect(replies(page).last()).toContainText('Here it is.')
  expect(await tone(page)).toBe('Be brief.')
})
