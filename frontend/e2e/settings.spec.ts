import { expect, test, type Page } from '@playwright/test'

// F-03-T04: Admin › Settings, with screenshots of each tab for the sign-off beside the prototype's
// Settings screen. Desktop width by default (Product Owner decision on issue #11). One setting is
// changed and put back to its default, so a run leaves the values as it found them. Needs an
// account holding the settings permissions (invented data only).

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${project}-settings-${name}.png`, fullPage: true })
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

const AREAS = [
  'Organisation and print', 'Numbering', 'Security', 'Registration', 'Appointments', 'Consultation',
  'Procedures and packages', 'Follow-ups', 'Pharmacy and stock', 'Billing and payments', 'Messages',
  'Outside locations', 'Reports and data', 'Migration',
]

test('admin settings: tabs, rows, branding, licence, print header and number series', async ({ page }, info) => {
  const project = info.project.name
  await signIn(page)
  if (project === 'mobile') await page.getByRole('button', { name: 'Menu' }).click()
  await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Settings' }).click()
  await expect(page.getByRole('heading', { name: 'Settings', level: 1 })).toBeVisible()

  const tabs = page.getByRole('navigation', { name: 'Settings sections' })
  await expect(tabs.getByRole('link')).toHaveText(AREAS)
  await expect(tabs.getByRole('link', { name: 'Organisation and print' })).toHaveAttribute('aria-current', 'page')

  await test.step('organisation and print', async () => {
    await expect(page.getByText('Paper size: pharmacy bill', { exact: true })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Print header preview' })).toBeVisible()
    await expect(page.getByRole('form', { name: 'Branding' }).getByLabel(/Display name/)).toBeVisible()
    await expect(page.getByRole('form', { name: 'Licence' }).getByLabel(/Users allowed/)).toBeVisible()
    await noSideways(page)
    await shot(page, '01-organisation', project)
  })

  await test.step('numbering: the series list and the edit dialog', async () => {
    await tabs.getByRole('link', { name: 'Numbering' }).click()
    const table = page.getByRole('table', { name: 'Number series' })
    await expect(table).toBeVisible()
    await expect(table.getByText('Patient number', { exact: true }).first()).toBeVisible()
    await noSideways(page)
    await shot(page, '02-numbering', project)
    await table.getByRole('button', { name: /^Edit Patient number/ }).first().click()
    const dialog = page.getByRole('dialog', { name: /^Patient number/ })
    await expect(dialog.getByLabel(/Format/)).toBeFocused()
    // A next number below 1 is refused on the screen (the server refusal of a lower number is in
    // settings.test.tsx: a raise here could not be undone).
    await dialog.getByLabel(/Next number/).fill('0')
    await dialog.getByRole('button', { name: 'Save' }).click()
    await expect(dialog.getByText('Enter a whole number from 1')).toBeVisible()
    await shot(page, '03-series-dialog', project)
    // The series form is a side panel: with a typed value, closing asks before it discards.
    await page.keyboard.press('Escape')
    await page.getByRole('dialog', { name: 'Discard the changes?' }).getByRole('button', { name: 'Discard' }).click()
    await expect(dialog).toBeHidden()
  })

  await test.step('security: a change saves at once and goes back to the default', async () => {
    await tabs.getByRole('link', { name: 'Security' }).click()
    const row = page.locator('[data-setting-row]').filter({ hasText: 'Lock-out minutes' })
    const input = row.getByRole('spinbutton', { name: 'Lock-out minutes' })
    await expect(input).toHaveValue('15')
    await input.fill('20')
    await input.press('Enter')
    await expect(row.getByText(/Changed by/)).toBeVisible()
    await expect(row.getByRole('button', { name: 'Use the default' })).toBeVisible()
    const installation = page.locator('[data-setting-row]').filter({ hasText: 'Sign-in attempts per minute' })
    await expect(installation.getByText('Set by the server installation')).toBeVisible()
    await expect(installation.getByRole('spinbutton')).toHaveCount(0)
    await expect(page.locator('[data-setting-row]').filter({ hasText: 'Bill cancellation window' }).getByText('Later stage')).toHaveCount(0) // live since F-11
    await noSideways(page)
    await shot(page, '04-security', project)
    await row.getByRole('button', { name: 'Use the default' }).click()
    await expect(row.getByRole('spinbutton', { name: 'Lock-out minutes' })).toHaveValue('15')
  })

  await test.step('the other areas', async () => {
    for (const [i, area] of AREAS.slice(3).entries()) {
      await tabs.getByRole('link', { name: area }).click()
      await expect(tabs.getByRole('link', { name: area })).toHaveAttribute('aria-current', 'page')
      await expect(page.getByRole('heading', { name: area, level: 2 })).toBeVisible()
      await expect(page.getByText('Loading settings…')).toHaveCount(0)
      await noSideways(page)
      await shot(page, `${String(i + 5).padStart(2, '0')}-${area.toLowerCase().replace(/[^a-z]+/g, '-')}`, project)
    }
  })

  if (project !== 'mobile') {
    await test.step('keyboard moves along the tabs', async () => {
      await tabs.getByRole('link', { name: 'Organisation and print' }).focus()
      await page.keyboard.press('Tab')
      await expect(tabs.getByRole('link', { name: 'Numbering' })).toBeFocused()
      await page.keyboard.press('Enter')
      await expect(tabs.getByRole('link', { name: 'Numbering' })).toHaveAttribute('aria-current', 'page')
    })
  }
})
