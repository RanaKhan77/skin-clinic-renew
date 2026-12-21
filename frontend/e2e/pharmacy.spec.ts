import { expect, test, type Locator, type Page } from '@playwright/test'

// F-14-T6 (Master PRD F-14-T06; PRD #86 req. 2, 4, 5, 6, 13; AC-PHA-03): Pharmacy › Purchases, Stock and Suppliers at desktop
// width, with screenshots for the sign-off beside the prototype's stock and supplier-invoice pages. Tablet runs in the later
// pass and mobile web is paused (Product Owner decision 7744215012 on #11).
//
// Needs the lane's invented data (seed: a pharmacist and an administrator with one invented password in E2E_PASSWORD; the
// invented suppliers "Invented Supplies" and "Invented Far Traders", the items "Invented Calm Cream" and "Invented Exam
// Gloves", a stock adjustment reason "Invented used in clinic", the payment mode Cash, and a branch with a state). A run
// enters two invented invoices, adjusts a batch, returns stock and pays both invoices with one payment.

const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)
const PHARMACIST = process.env.E2E_PHARMACIST ?? 'e2e14.pharmacist'
const ADMIN = process.env.E2E_ADMIN ?? 'e2e14.admin'
const SUPPLIER = 'Invented Supplies'
const RUN = String(Date.now()).slice(-6)

test.skip(!PASSWORD, 'Set E2E_PASSWORD (and the seeded users) for the pharmacy test')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-pharmacy-${name}.png`, fullPage: true })
}

async function signIn(page: Page, login: string) {
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(login)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
}

/** A labelled field; a required one carries an asterisk after its name. */
const field = (scope: Page | Locator, name: string) => scope.getByLabel(new RegExp(`^${name}(\\s*\\*)?$`))

const menu = (page: Page, name: string) => page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name, exact: true })

/** Enters one invented supplier invoice with a single line and saves it; returns once the entry number is shown. */
async function enterInvoice(page: Page, number: string, line: { item: string; batch: string; qty: string; free: string; rate: string; mrp: string }) {
  await field(page, 'Supplier').selectOption({ label: SUPPLIER })
  await field(page, 'Invoice number').fill(number)
  await page.getByLabel('Item, line 1', { exact: true }).selectOption({ label: line.item })
  await page.getByLabel('Batch, line 1', { exact: true }).fill(line.batch)
  await page.getByLabel('Expiry, line 1', { exact: true }).fill('2028-06-30')
  await page.getByLabel('Quantity, line 1', { exact: true }).fill(line.qty)
  await page.getByLabel('Free quantity, line 1', { exact: true }).fill(line.free)
  await page.getByLabel('Rate, line 1', { exact: true }).fill(line.rate)
  await page.getByLabel('MRP, line 1', { exact: true }).fill(line.mrp)
  // The totals are the server's: inside the state, so CGST and SGST.
  const totals = page.getByRole('group', { name: 'Invoice totals' })
  await expect(totals).toBeVisible({ timeout: 10_000 })
  await expect(totals.getByText('CGST')).toBeVisible()
  await expect(totals.getByText('SGST')).toBeVisible()
}

test('pharmacy: enter invoices, see the stock, adjust a batch, return to the supplier, pay two invoices, read the ledger', async ({ page }, info) => {
  const project = info.project.name
  const first = `E2E-${RUN}-A`
  const second = `E2E-${RUN}-B`
  const batchA = `EA${RUN}`
  const batchB = `EB${RUN}`
  await signIn(page, PHARMACIST)

  await test.step('the pharmacist enters an invented supplier invoice and stock is added by batch', async () => {
    await menu(page, 'Purchases').click()
    await expect(page.getByRole('heading', { name: 'Purchases' })).toBeVisible()
    await enterInvoice(page, first, { item: 'Invented Calm Cream', batch: batchA, qty: '20', free: '2', rate: '30', mrp: '55' })
    await expect(page.getByRole('region', { name: 'Previous purchase' })).toContainText('Previous purchase of Invented Calm Cream')
    await shot(page, 'purchases-entry', project)
    await page.getByRole('button', { name: 'Save invoice and add stock' }).click()
    await expect(page.getByText(new RegExp(`Invoice ${first} was saved as`))).toBeVisible()
    await enterInvoice(page, second, { item: 'Invented Exam Gloves · consumable', batch: batchB, qty: '50', free: '0', rate: '2.50', mrp: '4' })
    await page.getByRole('button', { name: 'Save invoice and add stock' }).click()
    await expect(page.getByText(new RegExp(`Invoice ${second} was saved as`))).toBeVisible()
    const list = page.getByRole('table', { name: 'Supplier invoices' })
    await expect(list.getByRole('row', { name: new RegExp(first) })).toBeVisible()
    await shot(page, 'purchases-list', project)
  })

  await test.step('the stock shows the batch with quantity plus free quantity (AC-PHA-03)', async () => {
    await menu(page, 'Stock').click()
    await expect(page.getByRole('heading', { name: 'Stock', exact: true })).toBeVisible()
    const batches = page.getByRole('table', { name: 'Batches of Invented Calm Cream' })
    await expect(batches.getByRole('row', { name: new RegExp(batchA) })).toContainText('22')
    await shot(page, 'stock', project)
  })

  await test.step('the pharmacist adjusts the batch with a reason', async () => {
    await page.getByRole('table', { name: 'Batches of Invented Calm Cream' }).getByRole('button', { name: `Adjust batch ${batchA}` }).click()
    const dialog = page.getByRole('dialog', { name: new RegExp(`Adjust stock · Invented Calm Cream · batch ${batchA}`) })
    await field(dialog, 'Direction').selectOption('out')
    await field(dialog, 'Quantity').fill('2')
    await field(dialog, 'Reason').selectOption({ label: 'Invented used in clinic' })
    await field(dialog, 'Note').fill('Invented: opened for a demonstration')
    await shot(page, 'stock-adjust', project)
    await dialog.getByRole('button', { name: 'Save adjustment' }).click()
    await expect(page.getByText(/Stock adjusted: 20 on hand/)).toBeVisible()
    await page.getByRole('link', { name: 'Adjustments', exact: true }).click()
    await expect(page.getByRole('table', { name: 'Adjustments' }).getByRole('row', { name: new RegExp(batchA) })).toContainText('Invented used in clinic')
    await page.getByRole('link', { name: 'Expiry', exact: true }).click()
    await expect(page.getByRole('table', { name: 'Expiry list' })).toBeVisible()
    await shot(page, 'stock-expiry', project)
  })

  await test.step('stock is returned to the supplier and the supplier is credited', async () => {
    await menu(page, 'Suppliers').click()
    await page.getByRole('link', { name: SUPPLIER, exact: true }).click()
    await expect(page.getByRole('heading', { name: SUPPLIER })).toBeVisible()
    await page.getByRole('button', { name: 'Return to supplier' }).click()
    const dialog = page.getByRole('dialog', { name: `Return to ${SUPPLIER}` })
    const invoice = field(dialog, 'Invoice')
    await invoice.selectOption({ label: (await invoice.locator('option', { hasText: first }).first().textContent()) ?? first })
    const line = field(dialog, 'Line')
    await line.selectOption({ label: `Invented Calm Cream · batch ${batchA}` })
    await expect(dialog.getByText(/On hand: 20/)).toBeVisible()
    await field(dialog, 'Quantity').fill('1')
    await field(dialog, 'Reason').fill(`Invented: damaged seal ${RUN}`)
    await shot(page, 'suppliers-return', project)
    await dialog.getByRole('button', { name: 'Return stock' }).click()
    await expect(page.getByText(/Return .* recorded: 1 × Invented Calm Cream/)).toBeVisible()
    await expect(page.getByRole('table', { name: 'Returns to the supplier' }).getByText(`Invented: damaged seal ${RUN}`)).toBeVisible()
  })

  await test.step('one payment settles two invoices, and the ledger shows it', async () => {
    await page.getByRole('button', { name: 'Record payment' }).click()
    const dialog = page.getByRole('dialog', { name: `Record payment · ${SUPPLIER}` })
    await field(dialog, 'Payment mode').selectOption({ label: 'Cash' })
    await field(dialog, 'Reference').fill(`E2E-PAY-${RUN}`)
    await field(dialog, 'Amount paid').fill('100')
    await dialog.getByLabel(`Apply to ${first}`).fill('60')
    await dialog.getByLabel(`Apply to ${second}`).fill('40')
    await expect(dialog.getByText(/₹0\.00 stays on account/)).toBeVisible()
    await shot(page, 'suppliers-payment', project)
    await dialog.getByRole('button', { name: 'Record payment' }).click()
    await expect(page.getByText(/Payment .* recorded\./)).toBeVisible()
    await expect(page.getByRole('table', { name: 'Payments' }).getByText(`E2E-PAY-${RUN}`)).toBeVisible()
    const ledger = page.getByRole('table', { name: 'Ledger' })
    await expect(ledger.getByRole('row', { name: /Payment/ }).first()).toBeVisible()
    await shot(page, 'suppliers-ledger', project)
  })

  await test.step('the supplier list shows what is owed', async () => {
    await menu(page, 'Suppliers').click()
    await expect(page.getByRole('table', { name: 'Suppliers' }).getByRole('row', { name: new RegExp(SUPPLIER) })).toBeVisible()
    await shot(page, 'suppliers', project)
  })
})

test('pharmacy: the branch form has a State field that decides the GST split', async ({ page }, info) => {
  await signIn(page, ADMIN)
  await menu(page, 'Branches & locations').click()
  await page.getByRole('button', { name: /^Edit / }).first().click()
  const dialog = page.getByRole('dialog', { name: /^Edit location/ })
  await expect(dialog.getByLabel(/^State/)).toBeVisible()
  await expect(dialog.getByLabel(/^State/).locator('option').nth(1)).toBeAttached({ timeout: 10_000 })
  await shot(page, 'branch-state', info.project.name)
})
