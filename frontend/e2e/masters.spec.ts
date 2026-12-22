import { expect, test, type Page } from '@playwright/test'

// F-04-T5 (Master PRD F-04-T07; PRD #25 req. 10): Admin › Masters and pricing at desktop width, with
// screenshots for the sign-off beside the prototype's "Masters & pricing" screens (simple list,
// procedure and pricing, doctor, corporate discount). Tablet runs in the later pass and mobile web
// is paused (Product Owner decision 7744215012 on #11). Needs an account with the masters
// permissions and a few invented masters (invented data only). Forms are opened and cancelled;
// the one change is an invented simple-list value, added, deactivated and reactivated (values are
// never deleted, inv#5).

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-masters-${name}.png`, fullPage: true })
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

/** Opens a master from the left-hand list (desktop) or the picker (narrower widths). */
async function openMaster(page: Page, title: string) {
  const side = page.getByRole('navigation', { name: 'Masters' })
  const picker = page.getByRole('combobox', { name: 'Master list' })
  await expect(side.or(picker).first()).toBeVisible()
  if (await side.isVisible()) await side.getByRole('link', { name: new RegExp(`^${title}`) }).click()
  else {
    const value = await picker.locator('option', { hasText: new RegExp(`^${title} \\(`) }).getAttribute('value')
    await picker.selectOption(value!)
  }
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
}

test('masters and pricing: simple list, procedures, doctors, corporate discounts, import', async ({ page }, info) => {
  const project = info.project.name
  await signIn(page)
  await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Masters & pricing' }).click()
  await expect(page.getByRole('heading', { name: 'Masters and pricing' })).toBeVisible()
  await test.step('simple list: search, filter, locked value, inline add, deactivate and reactivate', () => simpleList(page, project))
  await test.step('procedures and pricing: list, form with rate history and required details', () => procedures(page, project))
  await test.step('doctors: list, form with branches, timings and linked user', () => doctors(page, project))
  await test.step('corporate discounts: list and form', () => corporate(page, project))
  await test.step('import dialog opens and closes', () => importDialog(page, project))
  await test.step('keyboard reaches the list controls in order', () => keyboard(page))
})

async function simpleList(page: Page, project: string) {
  await openMaster(page, 'Payment modes')
  const table = page.getByRole('table', { name: 'Payment modes' })
  await expect(table).toBeVisible()
  const cash = table.getByRole('row').filter({ hasText: 'Cash' })
  await expect(cash.getByText('(locked: the system needs it)')).toBeVisible()
  await expect(cash.getByRole('button')).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Delete/ })).toHaveCount(0)
  await noSideways(page)
  await shot(page, '1-simple-list', project)

  const filters = page.getByRole('group', { name: 'Filter' })
  await filters.getByRole('button', { name: /^Inactive/ }).click()
  await expect(filters.getByRole('button', { name: /^Inactive/ })).toHaveAttribute('aria-pressed', 'true')
  await expect(table.getByText('Cheque (sample)')).toBeVisible()
  await expect(table.getByText('Cash', { exact: true })).toHaveCount(0)
  await filters.getByRole('button', { name: /^All/ }).click()
  const search = page.getByRole('searchbox', { name: 'Search payment modes' })
  await search.fill('zzz-no-such-value')
  await expect(page.getByText('Nothing matches')).toBeVisible()
  await search.fill('')

  // An invented value: added inline, then deactivated and reactivated (never deleted).
  const value = `Sample voucher ${Date.now().toString(36)}`
  const add = page.getByRole('form', { name: 'Add a value' })
  await add.getByRole('textbox', { name: 'New value' }).fill(value)
  await add.getByRole('button', { name: 'Add' }).click()
  const row = table.getByRole('row').filter({ hasText: value })
  await expect(row.getByText('Active', { exact: true })).toBeVisible()
  await row.getByRole('button', { name: `Deactivate ${value}` }).click()
  await expect(row.getByText('Inactive', { exact: true })).toBeVisible()
  await row.getByRole('button', { name: `Activate ${value}` }).click()
  await expect(row.getByText('Active', { exact: true })).toBeVisible()

  // Payment modes carry a field of their own since F-11, so the button reads Edit, not Rename.
  await row.getByRole('button', { name: new RegExp(`^(Rename|Edit) ${value}$`) }).click()
  const rename = page.getByRole('dialog', { name: new RegExp(`^(Rename|Edit) · ${value}$`) })
  await expect(rename.getByRole('textbox', { name: /Name/ })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(rename).toBeHidden()
}

async function procedures(page: Page, project: string) {
  await openMaster(page, 'Procedures and pricing')
  const table = page.getByRole('table', { name: 'Procedures and pricing' })
  const peel = table.getByRole('row').filter({ hasText: 'Sample chemical peel' })
  await expect(peel.getByText(/3,500\.00/)).toBeVisible()
  await expect(peel.getByText('GST 18%')).toBeVisible()
  await expect(table.getByText('…')).toHaveCount(0) // every row's rate has loaded
  await noSideways(page)
  await shot(page, '2-procedures', project)

  await peel.getByRole('button', { name: 'Edit Sample chemical peel' }).click()
  const form = page.getByRole('dialog', { name: 'Edit procedure · Sample chemical peel' })
  await expect(form.getByRole('table', { name: 'Rate history' })).toBeVisible()
  await expect(form.getByRole('table', { name: 'Rate history' }).getByText('In force')).toBeVisible()
  await expect(form.getByRole('group', { name: 'Add a rate from date' })).toBeVisible()
  await expect(form.getByRole('table', { name: 'Required details' })).toBeVisible()
  await shot(page, '3-procedure-form', project)
  await form.getByRole('table', { name: 'Required details' }).scrollIntoViewIfNeeded()
  await shot(page, '3b-procedure-rates-and-details', project)
  await form.getByRole('button', { name: 'Cancel' }).click()
  await expect(form).toBeHidden()
}

async function doctors(page: Page, project: string) {
  await openMaster(page, 'Doctors')
  const table = page.getByRole('table', { name: 'Doctors' })
  const doctor = table.getByRole('row').filter({ hasText: 'Dr. Sample Varma' })
  await expect(doctor.getByText('REG-S-1001')).toBeVisible()
  await expect(doctor.getByText('15 min')).toBeVisible()
  await expect(doctor.getByText(/E2EM1/)).toBeVisible()
  await expect(table.getByText('…')).toHaveCount(0) // every row's branches have loaded
  await noSideways(page)
  await shot(page, '4-doctors', project)

  await doctor.getByRole('button', { name: 'Edit Dr. Sample Varma' }).click()
  const form = page.getByRole('dialog', { name: 'Edit doctor · Dr. Sample Varma' })
  await expect(form.getByRole('group', { name: 'Consults at' })).toBeVisible()
  await expect(form.getByRole('table', { name: 'Weekly timings' }).getByRole('combobox', { name: 'Day, row 1' })).toBeVisible()
  await expect(form.getByRole('combobox', { name: 'Linked user' })).toBeVisible()
  // Every timing column, Valid to included, fits the dialog without a sideways scroll (Verify R8).
  const timings = form.getByRole('table', { name: 'Weekly timings' })
  const clipped = await timings.evaluate((t) => (t.parentElement ? t.parentElement.scrollWidth - t.parentElement.clientWidth : 0))
  expect(clipped, 'the weekly timings table must not scroll sideways').toBeLessThanOrEqual(0)
  await shot(page, '5-doctor-form', project)
  await form.getByRole('combobox', { name: 'Linked user' }).scrollIntoViewIfNeeded()
  await shot(page, '5b-doctor-branches-timings-user', project)
  await page.keyboard.press('Escape')
  await expect(form).toBeHidden()
}

async function corporate(page: Page, project: string) {
  await openMaster(page, 'Corporate discounts')
  const table = page.getByRole('table', { name: 'Corporate discounts' })
  const scheme = table.getByRole('row').filter({ hasText: 'Sample staff scheme' })
  await expect(scheme.getByText('10%')).toBeVisible()
  await noSideways(page)
  await shot(page, '6-corporate', project)
  await scheme.getByRole('button', { name: 'Edit Sample staff scheme' }).click()
  const form = page.getByRole('dialog', { name: 'Edit scheme · Sample staff scheme' })
  await expect(form.getByRole('textbox', { name: /Discount %/ })).toHaveValue(/^10/)
  await expect(form.getByRole('checkbox', { name: /Active/ })).toBeChecked()
  await shot(page, '7-corporate-form', project)
  await form.getByRole('button', { name: 'Cancel' }).click()
  await expect(form).toBeHidden()
}

async function importDialog(page: Page, project: string) {
  await openMaster(page, 'Payment modes')
  await page.getByRole('button', { name: 'Import' }).click()
  const dialog = page.getByRole('dialog', { name: 'Import · Payment modes' })
  await expect(dialog.getByRole('button', { name: 'Download the template' })).toBeVisible()
  await expect(dialog.getByRole('button', { name: 'Check the file' })).toBeDisabled()
  await shot(page, '8-import', project)
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(dialog).toBeHidden()
}

async function keyboard(page: Page) {
  const search = page.getByRole('searchbox', { name: 'Search payment modes' })
  await search.focus()
  await page.keyboard.press('Tab')
  const all = page.getByRole('group', { name: 'Filter' }).getByRole('button', { name: /^All/ })
  await expect(all).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(all).toHaveAttribute('aria-pressed', 'true')
}
