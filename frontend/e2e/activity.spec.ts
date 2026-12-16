import { expect, test, type Page } from '@playwright/test'

// F-21: Top bar › Bell and Admin › Activity history, with screenshots for the sign-off beside the
// prototype. Read-only toward clinic data: the bell's list is opened and closed (nothing is marked
// read), and the activity history only searches. Needs an account holding audit.view whose
// organisation has invented notifications (Synthetic.notifications). Invented data only.

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${project}-f21-${name}.png`, fullPage: true })
}

async function noSideways(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow, 'page must not scroll sideways').toBeLessThanOrEqual(0)
}

test('bell and activity history', async ({ page }, info) => {
  const project = info.project.name
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(LOGIN!)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })

  await test.step('bell: count, list, keyboard', async () => {
    const bell = page.getByRole('button', { name: /^Notifications, \d+ unread$/ })
    await expect(bell).toBeVisible()
    await bell.focus()
    await page.keyboard.press('Enter')
    const panel = page.getByRole('region', { name: 'Notifications' })
    await expect(panel).toBeVisible()
    await expect(panel.getByRole('listitem').first()).toBeVisible()
    await noSideways(page)
    await shot(page, '1-bell', project)
    await page.keyboard.press('Escape')
    await expect(panel).toBeHidden()
    await expect(bell).toBeFocused()
  })

  await test.step('activity history: list, values, filters', async () => {
    await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Activity history' }).click()
    await expect(page.getByRole('heading', { name: 'Activity history' })).toBeVisible()
    const list = page.getByRole('table', { name: 'Activity' })
    await expect(list).toBeVisible()
    await noSideways(page)
    await shot(page, '2-activity', project)

    const values = list.getByRole('button', { name: /^Show values: / }).first()
    await values.click()
    await expect(values).toHaveAttribute('aria-expanded', 'true')
    await expect(page.getByRole('table', { name: /^Values before and after: / }).first()).toBeVisible()
    await shot(page, '3-activity-values', project)

    const form = page.getByRole('form', { name: 'Search the activity' })
    await form.getByLabel('Activity type').selectOption({ label: 'Signed in' })
    await form.getByRole('button', { name: 'Search' }).click()
    await expect(list.getByRole('row').nth(1)).toContainText('Signed in')
    await shot(page, '4-activity-filtered', project)
    await form.getByLabel('Record type').selectOption({ label: 'Branch' })
    await form.getByLabel('Record number').fill('999999')
    await form.getByRole('button', { name: 'Search' }).click()
    await expect(page.getByText('No matching activity')).toBeVisible()
    await form.getByRole('button', { name: 'Clear filters' }).click()
    await expect(list).toBeVisible()
  })
})
