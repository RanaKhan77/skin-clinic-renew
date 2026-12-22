import { expect, test, type Locator, type Page } from '@playwright/test'

// F-06-T4 (Master PRD F-06-T05; PRD #44 req. 11): Reception › Register / search and Reception ›
// Patients at desktop width, with screenshots for the sign-off beside the prototype's "Register or
// find a patient" and "Patients" screens. Tablet runs in the later pass and mobile web is paused
// (Product Owner decision 7744215012 on #11). Needs an account with the patients permissions, a
// doctor with fees at the signed-in branch and a few invented patients (invented data only). The
// test registers invented patients with a unique mobile each run; nothing is deleted (inv#5): the
// duplicate it makes is closed and reopened.

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-reception-${name}.png`, fullPage: true })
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

const stamp = Date.now().toString()
const MOBILE = `9${stamp.slice(-9)}`
// Invented names made of random letters, so no earlier run's patient (or an invented seed patient)
// is a similar name: the duplicate list then shows only the same mobile.
const word = (length: number) => {
  const letters = Array.from({ length }, () => 'abcdefghijklmnopqrstuvwxyz'[Math.floor(Math.random() * 26)]).join('')
  return letters[0]!.toUpperCase() + letters.slice(1)
}
const FIRST = `${word(6)} ${word(7)}`
const SECOND = `${word(7)} ${word(6)}`

async function fillNewPatient(form: Locator, name: string, mobile: string) {
  await form.getByLabel(/^Full name/).fill(name)
  await form.getByLabel(/^Mobile/).fill(mobile)
  await form.getByLabel(/Age \(years\)/).fill('34')
  await form.getByLabel(/^Gender/).selectOption({ index: 1 })
  await form.getByLabel(/^Doctor/).selectOption({ index: 1 })
}

test('reception: search, register through the duplicate list, open a visit, print, edit, close and reopen', async ({ page }, info) => {
  const project = info.project.name
  await signIn(page)
  const nav = page.getByRole('navigation', { name: 'Main menu' })
  await expect(nav.getByRole('link', { name: 'Register / search' })).toBeVisible()
  await nav.getByRole('link', { name: 'Register / search' }).click()
  await expect(page.getByRole('heading', { name: 'Register or find a patient' })).toBeVisible()

  await test.step('search first: the recent patients, then a search, with the details panel', async () => {
    const table = page.getByRole('table', { name: 'Search results' })
    await expect(table).toBeVisible()
    await expect(table.getByText('No visit yet').or(table.getByText(/Invented/).first()).first()).toBeVisible()
    await noSideways(page)
    await shot(page, '1-register', project)
    await page.getByRole('searchbox', { name: /Name, mobile or patient ID/ }).fill('zzz-no-such-person')
    await expect(page.getByText('No match')).toBeVisible()
    await page.getByRole('searchbox', { name: /Name, mobile or patient ID/ }).fill('Invented')
    await expect(table.getByRole('row').nth(1)).toBeVisible()
    await table.getByRole('button', { name: /^Details of / }).first().click()
    const panel = page.getByRole('region', { name: 'Patient details' })
    await expect(panel.getByRole('table', { name: 'Past visits' })).toBeVisible()
    await shot(page, '2-details-and-visits', project)
    await panel.getByRole('button', { name: 'Hide' }).click()
    await page.getByRole('searchbox', { name: /Name, mobile or patient ID/ }).fill('')
  })

  await test.step('register a new invented patient: charges from the server, the visit opens, the OP slip prints', async () => {
    const form = page.getByRole('form', { name: 'New patient' })
    await fillNewPatient(form, FIRST, MOBILE)
    const charges = form.getByRole('group', { name: 'Charges due' })
    await expect(charges).toContainText('500.00')
    await expect(charges).toContainText('200.00')
    await noSideways(page)
    await shot(page, '3-new-patient-form', project)
    await form.getByRole('button', { name: 'Save and open visit' }).click()
    const slip = page.getByRole('dialog', { name: 'OP slip' })
    await expect(slip).toBeVisible()
    await expect(slip).toContainText('OP')
    await shot(page, '4-op-slip', project)
    // Printing: only the sheet reaches the paper; the menu and the page behind are left out.
    await page.emulateMedia({ media: 'print' })
    await expect(page.getByRole('article', { name: 'OP slip' })).toBeVisible()
    await expect(nav).toBeHidden()
    await expect(page.getByRole('button', { name: 'Print' })).toBeHidden()
    await page.emulateMedia({ media: 'screen' })
    await expect(nav).toBeVisible()
    await slip.getByRole('button', { name: 'Done' }).click()
    await expect(page.getByText(/saved and visit .* opened/)).toBeVisible()
  })

  await test.step('the same mobile lists the first patient before a second can be saved', async () => {
    const form = page.getByRole('form', { name: 'New patient' })
    await fillNewPatient(form, SECOND, MOBILE)
    await expect(form.getByRole('group', { name: 'Possible duplicates' })).toContainText(FIRST)
    await form.getByRole('button', { name: 'Save and open visit' }).click()
    const list = form.getByRole('group', { name: 'Possible duplicates' })
    await expect(list.getByRole('button', { name: 'Different person: save as new' })).toBeVisible()
    await shot(page, '5-possible-duplicates', project)
    await list.getByRole('button', { name: `New visit for ${FIRST}` }).click()
    const dialog = page.getByRole('dialog', { name: `New visit · ${FIRST}` })
    await expect(dialog).toBeVisible()
    await dialog.getByLabel(/^Doctor/).selectOption({ index: 1 })
    await expect(dialog.getByRole('group', { name: 'Charges due' })).toContainText('₹')
    await shot(page, '6-new-visit-dialog', project)
    // A doctor was chosen, so the side panel asks before it discards.
    await dialog.getByRole('button', { name: 'Cancel' }).click()
    await page.getByRole('dialog', { name: 'Discard the changes?' }).getByRole('button', { name: 'Discard' }).click()
    await list.getByRole('button', { name: 'Different person: save as new' }).click()
    const slip = page.getByRole('dialog', { name: 'OP slip' })
    await expect(slip).toBeVisible()
    await slip.getByRole('button', { name: 'Done' }).click()
  })

  await test.step('a new visit for an existing patient opens from the search result', async () => {
    await page.getByRole('searchbox', { name: /Name, mobile or patient ID/ }).fill(FIRST)
    const row = page.getByRole('table', { name: 'Search results' }).getByRole('row').filter({ hasText: FIRST })
    await row.getByRole('button', { name: `New visit for ${FIRST}` }).click()
    const dialog = page.getByRole('dialog', { name: `New visit · ${FIRST}` })
    await dialog.getByLabel(/^Doctor/).selectOption({ index: 1 })
    await expect(dialog.getByRole('group', { name: 'Charges due' })).toContainText('₹')
    await dialog.getByRole('button', { name: 'Open visit' }).click()
    await page.getByRole('dialog', { name: 'OP slip' }).getByRole('button', { name: 'Done' }).click()
  })

  await test.step('Reception › Patients: list, filters, edit a mobile', async () => {
    await nav.getByRole('link', { name: 'Patients', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Patients' })).toBeVisible()
    await page.getByRole('searchbox', { name: /Search name, mobile or patient ID/ }).fill(FIRST)
    const table = page.getByRole('table', { name: 'Patients' })
    const row = table.getByRole('row').filter({ hasText: FIRST })
    await expect(row).toBeVisible()
    await page.getByRole('searchbox', { name: /Search name, mobile or patient ID/ }).fill('Invented')
    await expect(table.getByRole('row').nth(1)).toBeVisible()
    await page.getByRole('searchbox', { name: /Search name, mobile or patient ID/ }).fill('')
    await expect(page.getByText(/^\d+ patients$/)).toBeVisible()
    await noSideways(page)
    await shot(page, '7-patients', project)
    await page.getByRole('searchbox', { name: /Search name, mobile or patient ID/ }).fill(FIRST)
    await row.getByRole('button', { name: `Edit ${FIRST}` }).click()
    const edit = page.getByRole('dialog', { name: /^Edit details · / })
    await expect(edit.getByLabel(/^Mobile/)).toHaveValue(`+91${MOBILE}`)
    await shot(page, '8-edit-dialog', project)
    await edit.getByLabel(/^Mobile/).fill(`9${(Number(MOBILE.slice(1)) + 1).toString().padStart(9, '0')}`)
    await edit.getByRole('button', { name: 'Save changes' }).click()
    await expect(page.getByText(/Details of .* saved/)).toBeVisible()
  })

  await test.step('close the second record as a duplicate of the first, then reopen it', async () => {
    const search = page.getByRole('searchbox', { name: /Search name, mobile or patient ID/ })
    await search.fill(SECOND)
    const table = page.getByRole('table', { name: 'Patients' })
    const row = table.getByRole('row').filter({ hasText: SECOND })
    await row.getByRole('button', { name: `Close ${SECOND} as duplicate` }).click()
    const dialog = page.getByRole('dialog', { name: `Close duplicate · ${SECOND}` })
    await dialog.getByLabel(/^Find the record to keep/).fill(FIRST)
    const keep = dialog.getByLabel(/^Record to keep/)
    await expect(keep.locator('option', { hasText: FIRST })).toHaveCount(1)
    await keep.selectOption({ label: (await keep.locator('option', { hasText: FIRST }).textContent())! })
    await dialog.getByLabel(/^Reason/).fill('Registered twice')
    await shot(page, '9-close-dialog', project)
    await dialog.getByRole('button', { name: 'Close this record' }).click()
    await expect(page.getByText(/closed; .* is the record to use/)).toBeVisible()
    // It leaves the default list and shows under "Duplicates closed", linked to the kept patient.
    await expect(table.getByRole('row').filter({ hasText: SECOND })).toHaveCount(0)
    await page.getByRole('group', { name: 'Filter' }).getByRole('button', { name: /^Duplicates closed/ }).click()
    await search.fill(SECOND)
    const closed = table.getByRole('row').filter({ hasText: SECOND })
    await expect(closed).toContainText('kept as')
    await shot(page, '10-duplicates-closed', project)
    await closed.getByRole('button', { name: `Reopen ${SECOND}` }).click()
    const reopen = page.getByRole('dialog', { name: `Reopen · ${SECOND}` })
    await expect(reopen.getByRole('button', { name: 'Reopen this record' })).toBeEnabled()
    await reopen.getByRole('button', { name: 'Reopen this record' }).click()
    await expect(page.getByText(/reopened/)).toBeVisible()
  })

  await test.step('keyboard reaches the search and the filter chips in order', async () => {
    const search = page.getByRole('searchbox', { name: /Search name, mobile or patient ID/ })
    await search.focus()
    await page.keyboard.press('Tab')
    const all = page.getByRole('group', { name: 'Filter' }).getByRole('button', { name: /^All/ })
    await expect(all).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(all).toHaveAttribute('aria-pressed', 'true')
  })
})
