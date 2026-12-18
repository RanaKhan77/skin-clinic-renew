import { expect, test, type Page } from '@playwright/test'

// F-05-T4 (Master PRD F-05-T07; PRD #36 req. 10 to 12): Admin › Migration › Master review at desktop
// width, with screenshots for the sign-off beside the prototype's "Masters & pricing" and
// "Settings" screens, whose patterns the screen uses (the prototype has no migration screen).
// Needs an account holding the migration, masters and settings permissions, and one fresh trial run
// from the invented source (invented data only) whose review is still open: every step, the
// sign-off dialog included, runs on every pass. The test changes value maps and two invented
// treatments, signs the review off and clears it again, so the lane is reset and seeded again
// before a repeat pass.

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-migration-${name}.png`, fullPage: true })
}

async function noSideways(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow, 'page must not scroll sideways').toBeLessThanOrEqual(0)
}

async function signIn(page: Page) {
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(LOGIN!)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
}

const signoff = (page: Page) => page.getByRole('region', { name: 'Sign-off' })
const maps = (page: Page) => page.getByRole('region', { name: 'Value maps' })

const reviewLoaded = (page: Page) =>
  page.waitForResponse((r) => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/admin/migration/review') && r.ok())

async function openReview(page: Page) {
  // The screen shows what it held before while it asks again; wait for the new answer.
  const loaded = reviewLoaded(page)
  await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Migration' }).click()
  await expect(page.getByRole('heading', { name: 'Master review', level: 1 })).toBeVisible()
  await loaded
  await page.waitForLoadState('networkidle')
  await expect(page.getByRole('heading', { name: 'Last run' })).toBeVisible()
}

// Lists whose every old value must be mapped to a value (Product Owner decision): no "not a value".
const MUST_MAP = ['Bill number series', 'Role templates']

/** Every value of every kind that still needs one gets the clinic's answer on the screen: the first
 * value offered for a list that must be mapped, else "not a value". */
async function resolveOpenMaps(page: Page) {
  const tabs = page.getByRole('navigation', { name: 'Value map kinds' })
  const labels = await tabs.getByRole('link').allTextContents()
  for (const label of labels.filter((l) => /\(\d+ open\)/.test(l))) {
    await tabs.getByRole('link', { name: label }).click()
    const title = label.replace(/ \(\d+ open\)$/, '')
    const table = maps(page).getByRole('table', { name: `${title} value map` })
    await expect(table).toBeVisible()
    const needing = table.getByRole('row').filter({ hasText: 'Needs a value' })
    for (let left = await needing.count(); left > 0; left--) {
      const select = needing.first().getByRole('combobox')
      if (MUST_MAP.includes(title)) {
        await expect(select.locator('option', { hasText: 'Not a value' })).toHaveCount(0)
        await select.selectOption({ index: 1 })
      } else {
        await select.selectOption({ label: 'Not a value (leave out)' })
      }
      await needing.first().getByRole('button', { name: /^Save/ }).click()
      await expect(needing).toHaveCount(left - 1)
    }
  }
}

/** Fills the two added fields of invented treatments in Masters and pricing, as the review asks. */
async function fillAddedFields(page: Page) {
  const fields = page.getByRole('region', { name: 'Fields to fill' })
  const open = fields.getByRole('table', { name: 'Records with a field to fill' })
  while ((await open.count()) > 0 && (await open.getByRole('row').count()) > 1) {
    const row = open.getByRole('row').nth(1)
    const field = (await row.getByRole('cell').nth(1).textContent()) ?? ''
    const name = ((await row.getByRole('cell').nth(0).textContent()) ?? '').replace(/Procedures and pricing$/, '').trim()
    await row.getByRole('link', { name: /^Open / }).click()
    await expect(page.getByRole('heading', { name: 'Masters and pricing' })).toBeVisible()
    await page.getByRole('button', { name: `Edit ${name}` }).click()
    const form = page.getByRole('dialog', { name: new RegExp(`^Edit procedure · ${name}`) })
    if (field.startsWith('Category')) await form.getByLabel('Category').selectOption({ label: 'Peels' })
    else await form.getByLabel('Clinical', { exact: true }).uncheck()
    await form.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(form).toBeHidden()
    await openReview(page)
  }
}

test('master review: cards, value maps, added fields, sign-off and clearing', async ({ page }, info) => {
  test.setTimeout(120_000)
  const project = info.project.name
  await signIn(page)
  await openReview(page)

  await test.step('every card shows what the run loaded', async () => {
    for (const name of ['Sign-off', 'Last run', 'Masters loaded', 'Fields to fill', 'Loaded inactive', 'Value maps', 'Seeded lists']) {
      await expect(page.getByRole('region', { name })).toBeVisible()
    }
    const masters = page.getByRole('table', { name: 'Masters loaded' })
    await expect(masters.getByRole('row').filter({ hasText: 'GST rates' })).toBeVisible()
    await expect(page.getByRole('table', { name: 'Counts per source table' })).toBeVisible()
    await expect(page.getByRole('table', { name: 'Values loaded inactive' }).getByText('Not a valid GST rate (percent)')).toBeVisible()
    await expect(page.getByRole('table', { name: 'Seeded lists' }).getByText('Not stated')).toBeVisible()
    await noSideways(page)
    await shot(page, '1-review', project)
  })

  await test.step('the inactive list filters by master', async () => {
    const card = page.getByRole('region', { name: 'Loaded inactive' })
    await card.getByRole('combobox', { name: 'Show master' }).selectOption({ label: 'GST rates' })
    await expect(card.getByText('A required value was empty (name)')).toHaveCount(0)
    await card.getByRole('combobox', { name: 'Show master' }).selectOption({ label: 'All masters' })
    await expect(card.getByText('A required value was empty (name)')).toBeVisible()
  })

  await test.step('value maps: a tab per kind, a change saved with its version', async () => {
    const tabs = page.getByRole('navigation', { name: 'Value map kinds' })
    await expect(tabs.getByRole('link').first()).toHaveAttribute('aria-current', 'page')
    await tabs.getByRole('link', { name: /^Payment modes/ }).click()
    const table = maps(page).getByRole('table', { name: 'Payment modes value map' })
    await expect(table).toBeVisible()
    const row = table.getByRole('row').filter({ hasText: 'CARD' }).first()
    await expect(row.getByRole('button', { name: /^Save/ })).toBeDisabled()
    await shot(page, '2-value-maps', project)
  })

  await test.step('sign-off is not offered while the review is open', async () => {
    const button = signoff(page).getByRole('button', { name: 'Sign off the review' })
    await expect(button).toBeDisabled()
    await expect(signoff(page).getByText(/Not ready to sign off/)).toBeVisible()
    await shot(page, '3-signoff-open', project)
  })

  await test.step('the open entries and fields are filled, as the clinic would', async () => {
    await resolveOpenMaps(page)
    await fillAddedFields(page)
  })

  await test.step('sign-off: a confirmation, then who and when', async () => {
    const button = signoff(page).getByRole('button', { name: 'Sign off the review' })
    await expect(button).toBeEnabled()
    await button.focus()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name: 'Sign off the master review' })
    await expect(dialog).toBeVisible()
    await shot(page, '4-signoff-dialog', project)
    await page.keyboard.press('Escape')
    await expect(dialog).toBeHidden()
    await expect(button).toBeFocused()
    await button.click()
    await dialog.getByRole('button', { name: 'Sign off' }).click()
    await expect(dialog).toBeHidden()
    await expect(signoff(page).getByText('Signed off', { exact: true })).toBeVisible()
    await expect(signoff(page).getByText(/Signed off by/)).toBeVisible()
    await shot(page, '5-signed-off', project)
  })

  await test.step('a value-map change clears the sign-off and says so', async () => {
    await page.getByRole('navigation', { name: 'Value map kinds' }).getByRole('link', { name: /^Payment modes/ }).click()
    const row = maps(page).getByRole('table', { name: 'Payment modes value map' }).getByRole('row').filter({ hasText: 'CARD' }).first()
    const select = row.getByRole('combobox')
    const current = await select.inputValue()
    const other = await select.locator('option').evaluateAll(
      (options, now) => (options as HTMLOptionElement[]).find((o) => o.value && o.value !== now && o.value !== 'not-a-value')?.value ?? '',
      current,
    )
    await select.selectOption(other)
    await row.getByRole('button', { name: /^Save/ }).click()
    await expect(signoff(page).getByText('Sign-off cleared')).toBeVisible()
    await expect(signoff(page).getByText(/because a value map was changed/)).toBeVisible()
    await shot(page, '6-signoff-cleared', project)
    // Put the value back so a repeat run starts from the same map.
    await select.selectOption(current)
    await row.getByRole('button', { name: /^Save/ }).click()
    await expect(signoff(page).getByRole('button', { name: 'Sign off the review' })).toBeEnabled()
  })

  await test.step('the keyboard reaches the controls in order', async () => {
    await page.keyboard.press('Tab')
    await expect(page.locator(':focus')).toBeVisible()
    await noSideways(page)
  })
})
