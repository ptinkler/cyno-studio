import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send, setMode } from './studio'

// The chat model can ask instead of making something: its options are buttons, with pictures where it names them.

test('a question shows its pictures as buttons, and a click answers it', async ({ page, mock }) => {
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
  const asked = replies(page).nth(2)
  await expect(asked).toContainText('Which picture should I start from?')
  const answers = asked.getByRole('group', { name: 'Answers' })
  await expect(answers.getByRole('button')).toHaveText(['Picture 1', 'Picture 2', 'Start afresh'])
  await expect(answers.getByRole('img', { includeHidden: true })).toHaveCount(0) // named by their words
  await expect(answers.locator('img')).toHaveCount(2)
  await expect(asked.locator('.media-grid')).toHaveCount(0)

  await page.reload() // the question waits
  await setMode(page, 'Image') // the answer still goes to the chat model
  await page.locator('.compose .ed').fill('a draft')
  await answers.getByRole('button', { name: 'Picture 1' }).click()
  await expect(replies(page)).toHaveCount(4)
  await expect(replies(page).last()).toContainText('You said: Picture 1')
  await expect(page.locator('.compose .ed')).toHaveText('a draft')
  await expect(answers.getByRole('button', { name: 'Picture 2' })).toBeDisabled()

  const last = (await mock.requests('/chat/completions')).at(-1)
  expect(JSON.stringify(last?.body)).toContain('their next message is the answer')
})
