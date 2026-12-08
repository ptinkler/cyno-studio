import { expect, test } from './fixtures'

// The page is served apart from the app server (nginx in production), so it can load while the server is down
// (starting up, running migrations). It says so and waits, rather than showing an empty studio with no login.

const NO_SERVER = { status: 502, contentType: 'text/html', body: '<html><body>502 Bad Gateway</body></html>' }

test('while the server is down the page says so, then loads the studio once it answers', async ({ page }) => {
  await page.route('**/api/**', route => route.fulfill(NO_SERVER))
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('Server is starting or unreachable')
  await expect(page.locator('.compose .ed')).toHaveCount(0)
  await expect(page.getByRole('dialog', { name: 'Sign in' })).toHaveCount(0)
  await page.unroute('**/api/**')
  await expect(page.locator('.compose .ed')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('an error the server itself returns is not taken for the server being down', async ({ page }) => {
  await page.route('**/api/chat/conversations*', route =>
    route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"busy"}' }),
  )
  await page.goto('/')
  await expect(page.locator('.compose .ed')).toBeVisible()
  await expect(page.getByText('Server is starting or unreachable')).toHaveCount(0)
})
