import type { Page } from '@playwright/test'
import { expect, test } from '../fixtures'
import { newThread, pickModel, replies, send, setMode } from '../studio'

// Screenshot comparisons of the Studio's main screens, in both themes. They catch what the behaviour tests cannot:
// a layout that moved, a colour that went, text that no longer fits. Baselines live in __screenshots__ and come from
// the Docker browser (`make e2e-visual`); after a change that is meant, `make e2e-visual-update` and look at the images.

const THEMES = ['light', 'dark'] as const
const SHOT = { stylePath: 'e2e/visual/visual.css' }

async function theme(page: Page, choice: (typeof THEMES)[number]): Promise<void> {
  await page.addInitScript(value => {
    localStorage.setItem('studio.theme', value)
  }, choice)
}

/** Fonts in, images decoded and the inspector settled: what a still picture needs. */
async function settled(page: Page): Promise<void> {
  await page.evaluate(() => document.fonts.ready)
  await expect
    .poll(() => page.evaluate(() => [...document.images].every(img => img.complete && img.naturalWidth > 0)))
    .toBe(true)
}

async function chatReply(page: Page): Promise<void> {
  await newThread(page)
  await pickModel(page, 'Chat', 'Venice: Mock Chat')
  await setMode(page, 'Auto')
  await send(page, 'Describe a lighthouse at dusk.')
  await expect(replies(page).last()).toContainText('You said: Describe a lighthouse at dusk.')
  await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')
}

async function imageReply(page: Page, prompt: string): Promise<void> {
  await newThread(page)
  await pickModel(page, 'Image', 'Venice: Mock Image')
  await setMode(page, 'Image')
  await send(page, prompt)
  await expect(replies(page).last().locator('.media-item.image img')).toBeVisible()
  await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')
}

/** A small one-colour PNG, made in the page (no image files kept in the repo for this). */
async function picture(page: Page, colour: string, name: string) {
  const base64 = await page.evaluate(c => {
    const canvas = document.createElement('canvas')
    canvas.width = 64
    canvas.height = 64
    const ctx = canvas.getContext('2d')
    if (ctx) {
      ctx.fillStyle = c
      ctx.fillRect(0, 0, 64, 64)
    }
    return canvas.toDataURL('image/png').split(',')[1] ?? ''
  }, colour)
  return { name, mimeType: 'image/png', buffer: Buffer.from(base64, 'base64') }
}

// Nothing about an account or a key may reach a committed picture, even the throwaway e2e ones: they are covered
const PRIVATE = ['.who', '.krow', '.kset']

async function shoot(page: Page, name: string): Promise<void> {
  await settled(page)
  const mask = PRIVATE.map(selector => page.locator(selector))
  await expect(page).toHaveScreenshot(`${name}.png`, { ...SHOT, mask, maskColor: '#888888' })
}

for (const choice of THEMES) {
  test.describe(choice, () => {
    test.beforeEach(async ({ page }) => {
      await theme(page, choice)
    })

    test('home, empty', async ({ page }) => {
      await newThread(page)
      await shoot(page, `home-${choice}`)
    })

    test('a chat thread', async ({ page }) => {
      await chatReply(page)
      await shoot(page, `chat-${choice}`)
    })

    test('an image reply', async ({ page }) => {
      await imageReply(page, 'a red barn')
      await shoot(page, `image-reply-${choice}`)
    })

    test('the model picker open', async ({ page }) => {
      await newThread(page)
      await page.locator('.side .picker-btn', { hasText: 'Image' }).click()
      await expect(page.locator('.picker-pop')).toBeVisible()
      await shoot(page, `picker-${choice}`)
    })

    test('a gallery thread with a picture', async ({ page }) => {
      await page.goto('/?new=gallery')
      await pickModel(page, 'Image', 'Venice: Mock Image')
      await send(page, 'a gallery picture')
      await expect(page.locator('.media-grid .tile:not(.state) img')).toBeVisible()
      await shoot(page, `gallery-${choice}`)
    })

    test('the media library', async ({ page }) => {
      await imageReply(page, 'a quiet harbour')
      await page.goto('/media')
      await expect(page.locator('.media-grid .tile')).toHaveCount(1)
      await shoot(page, `media-${choice}`)
      // A tile's buttons on hover, then the picture opened large
      const tile = page.locator('.media-grid .tile').first()
      await tile.hover()
      await shoot(page, `media-hover-${choice}`)
      await tile.click()
      await expect(page.locator('.gm-card')).toBeVisible()
      await shoot(page, `media-viewer-${choice}`)
    })

    test('the media picker', async ({ page }) => {
      await imageReply(page, 'a quiet harbour')
      await page.getByRole('button', { name: 'Add references — pick from your media or upload' }).click()
      const picker = page.getByRole('dialog', { name: 'Attach images' })
      await expect(picker.getByText('No uploads yet: drop or paste pictures below.')).toBeVisible() // it opens on uploads: none yet
      await picker.getByRole('button', { name: 'Filter', exact: true }).click()
      await picker.getByRole('group', { name: 'From' }).getByRole('button', { name: 'Generated', exact: true }).click()
      await shoot(page, `media-picker-filters-${choice}`)
      await picker.getByRole('button', { name: 'Filter', exact: true }).click()
      await expect(picker.locator('.media-grid .tile')).toHaveCount(1)
      await picker.locator('.media-grid .tile').first().click()
      await shoot(page, `media-picker-${choice}`)
    })

    test('a new character', async ({ page }) => {
      await page.goto('/characters')
      await page.getByRole('button', { name: 'New character' }).click()
      await expect(page.getByText('Drag & drop pictures here')).toBeVisible()
      await shoot(page, `character-editor-${choice}`)
      // All six pictures it can have, on one line
      const colours = ['#c0392b', '#2980b9', '#27ae60', '#8e44ad', '#d35400', '#16a085']
      const files = await Promise.all(colours.map((c, i) => picture(page, c, `p${String(i)}.png`)))
      await page.locator('.dropzone input[type=file]').setInputFiles(files)
      await expect(page.locator('.images .img')).toHaveCount(6)
      await shoot(page, `character-editor-full-${choice}`)
    })

    test('a character with looks, and the dialog for a new one', async ({ page }) => {
      await page.goto('/')
      await pickModel(page, 'Image', 'Venice: Mock Image')
      await page.goto('/characters')
      await page.getByRole('button', { name: 'New character' }).click()
      await page.locator('#char-name').fill('Linh')
      const shades = ['#c0392b', '#2980b9', '#27ae60']
      const files = await Promise.all(shades.map((c, i) => picture(page, c, `p${String(i)}.png`)))
      await page.locator('.dropzone input[type=file]').setInputFiles(files)
      await page.getByRole('button', { name: 'New look' }).click()
      await expect(page.locator('.pictures .img')).toHaveCount(0)
      await page.locator('.dropzone input[type=file]').setInputFiles(files)
      await expect(page.locator('.pictures .img')).toHaveCount(3)
      await shoot(page, `character-new-look-own-${choice}`)
      await page.getByRole('button', { name: 'Make a look with a model' }).click()
      const dialog = page.getByRole('dialog', { name: 'Make a look with a model' })
      await expect(dialog).toContainText('Mock Image')
      await shoot(page, `character-new-look-${choice}`)
      // Made for real, by the mock image model: saved with the character and ticked
      await dialog.getByLabel('Name').fill('Winter coat')
      await dialog.getByLabel('What changes').fill('a long navy coat')
      await dialog.getByRole('button', { name: 'Make look' }).click()
      await expect(dialog).toHaveCount(0)
      await expect(page.locator('.looks .tile.on')).toHaveText('Winter coat')
      await expect(page.locator('.pictures .img')).toHaveCount(1)
      await expect(page.locator('.toast-message')).toHaveCount(0, { timeout: 15_000 })
      await shoot(page, `character-looks-${choice}`)
    })

    test('a question with pictures to pick from', async ({ page }) => {
      await newThread(page)
      await pickModel(page, 'Chat', 'Venice: Mock Asker')
      await pickModel(page, 'Image', 'Venice: Mock Image')
      await setMode(page, 'Image')
      await send(page, 'a robot')
      await expect(replies(page).last().locator('.media-grid img')).toHaveCount(1)
      await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')
      await setMode(page, 'Auto')
      await send(page, 'move the arms')
      await expect(replies(page).last().getByRole('button', { name: 'Start afresh' })).toBeEnabled()
      await expect(page.locator('.toast-message')).toHaveCount(0, { timeout: 15_000 })
      await shoot(page, `question-${choice}`)
      await replies(page).last().getByRole('button', { name: 'Picture 1' }).click()
      await expect(replies(page).last()).toContainText('Here it is.')
      await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')
      await expect(page.locator('.toast-message')).toHaveCount(0, { timeout: 15_000 })
      await shoot(page, `question-answered-${choice}`)
    })

    test('two tries at a picture', async ({ page }) => {
      const on = await page.request.put('/api/chat/settings/check-pictures', { data: { check_pictures: true } })
      expect(on.ok()).toBe(true)
      await newThread(page)
      await pickModel(page, 'Chat', 'Venice: Mock Fixer')
      await pickModel(page, 'Image', 'Venice: Mock Image')
      await setMode(page, 'Auto')
      await send(page, 'a robot with two arms')
      await replies(page).last().getByRole('button', { name: 'Try again' }).click()
      await expect(replies(page).last().locator('.tries img')).toHaveCount(2)
      await expect(replies(page).last()).toContainText('Here it is.')
      await expect(page.locator('.compose .sendbtn')).toHaveAttribute('aria-label', 'Send')
      await shoot(page, `two-tries-${choice}`)
    })

    test('settings', async ({ page }) => {
      await page.goto('/settings')
      await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible()
      await shoot(page, `settings-${choice}`)
    })

    test('audio tuning on a Pollo voice model', async ({ page }) => {
      const keys = { venice: 'mock-key', pollo: 'mock-key' }
      expect((await page.request.put('/api/keys', { data: { keys } })).ok()).toBe(true)
      await newThread(page)
      await page.reload()
      await pickModel(page, 'Audio', 'Pollo: Seed Audio 1.0')
      await setMode(page, 'Audio')
      await expect(page.getByText('Tuning', { exact: true })).toBeVisible()
      await shoot(page, `audio-tuning-${choice}`)
    })

    test('video options, with a dropdown open', async ({ page }) => {
      const keys = { venice: 'mock-key', pollo: 'mock-key' }
      expect((await page.request.put('/api/keys', { data: { keys } })).ok()).toBe(true)
      await newThread(page)
      await page.reload()
      await pickModel(page, 'Video', 'Pollo: Seedance 2.6')
      await setMode(page, 'Video')
      await page.getByRole('button', { name: 'Custom' }).click()
      await expect(page.getByText('≈ $')).toBeVisible()
      await shoot(page, `video-options-${choice}`)
      await page.getByRole('combobox', { name: 'Ratio', exact: true }).click()
      await expect(page.getByRole('listbox')).toBeVisible()
      await shoot(page, `video-options-open-${choice}`)
    })

    test('a picture being made again', async ({ page }) => {
      await imageReply(page, 'a red fox')
      await replies(page).last().locator('.media-item.image').hover()
      await page.getByRole('button', { name: 'Redo picture', exact: true }).press('Enter') // the mock's tiny picture leaves its buttons under the sidebar
      await expect(page.locator('.redo-opts')).toBeVisible()
      await shoot(page, `redo-box-${choice}`)
    })

    test('a new preset, with a dropdown open', async ({ page }) => {
      await page.goto('/presets')
      await page
        .getByRole('button', { name: /new preset/i })
        .first()
        .click()
      await page.getByRole('combobox', { name: 'Mode', exact: true }).click()
      await expect(page.getByRole('listbox')).toBeVisible()
      await shoot(page, `preset-editor-${choice}`)
    })

    test('tools and library', async ({ page }) => {
      await page.goto('/tools')
      await expect(page.getByRole('heading', { level: 1, name: 'Tools & library' })).toBeVisible()
      await shoot(page, `tools-${choice}`)
    })

    test('characters, instructions and presets pages', async ({ page }) => {
      for (const [path, heading] of [
        ['/characters', 'Characters'],
        ['/instructions', 'Instructions'],
        ['/presets', 'Presets'],
      ] as const) {
        await page.goto(path)
        await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
        await shoot(page, `${heading.toLowerCase()}-${choice}`)
      }
    })

    test('the request log', async ({ page }) => {
      // A fixed log: the real one fills up with every other test's calls
      const at = (minutes: number): string => new Date(Date.now() - minutes * 60_000).toISOString()
      const call = { method: 'POST', flags: null, request: {}, response: {}, error: null }
      const entries: Record<string, unknown>[] = [
        {
          ...call,
          at: at(2),
          provider: 'venice',
          path: '/chat/completions',
          model: 'mock-chat',
          status: 200,
          seconds: 1.4,
        },
        {
          ...call,
          at: at(9),
          provider: 'venice',
          path: '/image/generate',
          model: 'mock-image',
          status: 200,
          seconds: 6.2,
        },
        {
          ...call,
          at: at(75),
          provider: 'openrouter',
          path: '/images',
          model: 'mock/picture',
          status: 502,
          seconds: 30,
          error: 'Bad gateway',
        },
        {
          ...call,
          at: at(60 * 26),
          provider: 'pollo',
          path: '/generation/kling',
          model: 'kling',
          status: 200,
          seconds: 2,
        },
      ]
      entries[0] = {
        ...entries[0],
        request: {
          model: 'mock-chat',
          messages: [
            { role: 'system', content: 'You are an assistant in a chat app.\n\nToday is Tuesday.' },
            {
              role: 'user',
              content: [
                { type: 'text', text: 'Paint a lighthouse at dusk' },
                { type: 'image_url', image_url: { url: 'data:image/jpeg;base64,… (357 KB)' } },
              ],
            },
            {
              role: 'assistant',
              content: 'Here is your lighthouse.',
              tool_calls: [
                {
                  id: 'c1',
                  type: 'function',
                  function: {
                    name: 'generate_image',
                    arguments: JSON.stringify({
                      prompt: 'A lighthouse on a rocky point at dusk, warm light',
                      aspect_ratio: '1:1',
                    }),
                  },
                },
              ],
            },
            { role: 'tool', tool_call_id: 'c1', content: '{"ok": true, "result": "Image generated"}' },
          ],
          stream: true,
        },
        response: { content: 'Done.', finish_reason: 'stop', usage: { prompt_tokens: 812, completion_tokens: 4 } },
      }
      await page.route('**/api/chat/request-log*', route => route.fulfill({ json: { entries } }))
      await page.goto('/requests')
      await expect(page.locator('.entry')).toHaveCount(entries.length)
      await shoot(page, `requests-${choice}`)
      await page.locator('.entry .row').first().click()
      await page.getByRole('searchbox', { name: 'Find in this request' }).fill('lighthouse')
      await shoot(page, `requests-open-${choice}`)
    })

    test('the delete confirmation', async ({ page }) => {
      await chatReply(page)
      const row = page.locator('.side .nrow', { hasText: 'Describe a lighthouse' })
      await row.hover()
      await row.getByRole('button', { name: 'Delete chat' }).click()
      await expect(page.getByRole('dialog')).toBeVisible()
      await shoot(page, `delete-dialog-${choice}`)
    })
  })
}

test.describe('a small laptop', () => {
  test.use({ viewport: { width: 1024, height: 700 } })

  test('home', async ({ page }) => {
    await newThread(page)
    await shoot(page, 'small-home')
  })

  test('a chat thread', async ({ page }) => {
    await chatReply(page)
    await shoot(page, 'small-chat')
  })
})

test.describe('a phone-sized window', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('home, and the sidebar opened over it', async ({ page }) => {
    await newThread(page)
    await shoot(page, 'phone-home')
    await page.locator('.side:not(.right) .rail').click()
    await shoot(page, 'phone-sidebar')
  })

  test('the inspector opened over the chat', async ({ page }) => {
    await newThread(page)
    await page.locator('.side.right .rail').click()
    await shoot(page, 'phone-inspector')
  })
})
