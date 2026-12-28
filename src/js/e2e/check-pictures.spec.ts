import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send, setMode } from './studio'

// "Check pictures": the chat model looks at its picture and asks; both tries stay in view until one is kept.

test('another picture is made only when asked for, and shown beside the first until one is kept', async ({ page }) => {
  await page.goto('/settings')
  const setting = page.getByRole('group', { name: 'Check pictures' })
  await expect(setting.getByRole('button', { name: 'Off' })).toHaveClass(/\bon\b/)
  await setting.getByRole('button', { name: 'On' }).click()
  await page.reload()
  await expect(setting.getByRole('button', { name: 'On' })).toHaveClass(/\bon\b/)

  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Fixer')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await send(page, 'a robot with two arms')
  const reply = replies(page).last()
  await expect(reply).toContainText('One arm is missing.')
  await expect(reply.locator('.media-grid img')).toHaveCount(1)
  await reply.getByRole('button', { name: 'Try again' }).click()
  const tries = reply.getByRole('group', { name: 'Pick a picture' })
  await expect(tries.getByRole('img')).toHaveCount(2)
  await expect(replies(page).last()).toContainText('Here it is.')

  const tops = await tries.getByRole('img').evaluateAll(imgs => imgs.map(img => img.getBoundingClientRect().top))
  expect(tops[0]).toBe(tops[1]) // beside each other, not one under the other

  await page.reload() // nothing is lost by not looking
  await expect(tries.getByRole('img')).toHaveCount(2)
  await tries.getByRole('button', { name: 'Keep this' }).first().click()
  await expect(tries).toHaveCount(0)
  await expect(replies(page).last().locator('.ver-nav')).toContainText('1/2')
})

test('while a reply is redone, what it cost before is not put down as its new text', async ({ page }) => {
  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Artist')
  await pickModel(page, 'Image', 'Venice: Mock Image (slow)')
  await setMode(page, 'Auto')
  await send(page, 'a robot')
  const reply = replies(page).last()
  await expect(reply.locator('.media-grid img')).toHaveCount(1)
  await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')

  await reply.getByRole('button', { name: 'Redo the whole response' }).click()
  await expect(reply.getByRole('button', { name: 'Stop' })).toBeVisible()
  await expect(reply.locator('.media-grid .media-pending')).toBeVisible() // the cost moves below it when it comes
  await reply.getByRole('button', { name: 'Cost breakdown' }).hover()
  await expect(reply.locator('.pop-label')).toHaveText(['Text, other versions', 'mock-image-slow, other versions'])
})
