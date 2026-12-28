import { expect, test } from './fixtures'
import { newThread, pickModel, replies, send } from './studio'

// "Allow retries": the chat model looks at its picture and tries once more; both stay in view until one is kept.

test('both tries are shown side by side until one is kept', async ({ page }) => {
  await page.goto('/settings')
  const setting = page.getByRole('group', { name: 'Allow retries' })
  await expect(setting.getByRole('button', { name: 'Off' })).toHaveClass(/\bon\b/)
  await setting.getByRole('button', { name: 'On' }).click()
  await page.reload()
  await expect(setting.getByRole('button', { name: 'On' })).toHaveClass(/\bon\b/)

  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Fixer')
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await send(page, 'a robot with two arms')
  const tries = replies(page).last().getByRole('group', { name: 'Pick a picture' })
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
